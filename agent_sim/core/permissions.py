"""Session permission rules, isolated worker policies and resolved file boundaries.

Rules use ``run_command(git status*)`` or ``edit_file(src/**)`` syntax.
Deny wins over ask and allow, including existing command/write allow lists.
This module gates tools and paths; it does not claim to sandbox shell programs.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from fnmatch import fnmatchcase, translate
from functools import lru_cache, wraps
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import socket
import sys
import threading
import time
from typing import Any
import unicodedata
from urllib.parse import unquote

from agent_sim.core.command_split import allow_segments, program_name, simple_commands

MODES = frozenset({"default", "plan", "acceptEdits", "bypassPermissions"})
_ALIASES = {"Bash": "run_command", "PowerShell": "run_command", "Edit": "edit_file",
            "Write": "write_file", "Read": "read_file", "Grep": "grep_search", "Glob": "find_files"}
# What acceptEdits lets through without asking: changing files inside the project. Deleting stays asked.
_EDIT_TOOLS = frozenset({"edit_file", "write_file", "multi_edit", "apply_patch", "create_directory"})
# A path rule is a rule about the file, not about one tool: written for any tool that changes files it
# holds for all of them (a deny on edit_file(config/**) also stops apply_patch and multi_edit), and
# written for a reading tool it holds for every tool that reads or shows a file (grep_search, file_diff,
# and the writers, whose diffs show the file too).
_WRITE_TOOLS = _EDIT_TOOLS | {"delete_file"}
_READ_TOOLS = frozenset({"read_file", "grep_search", "find_files", "list_directory", "file_diff", "get_file_stats",
                         "view_image"})
_PATH_KEYS = ("path", "file_path", "cwd", "other_path")
# Tools that run a command line. A rule written for run_command holds for all of them: the chat's
# console (terminal_run) must not be a way around "Deny always" on a command.
_COMMAND_TOOLS = frozenset({"run_command", "terminal_run"})
_ONLY_LOOKS = "<only looks>"  # run_command(<only looks>): the commands that change nothing (only_looks.py)
# What the model reads with a rule's refusal: without it a model writes the file with a shell command.
RULE_STANDS = ("The user set this rule. Do not get around it: not with another tool, a shell command, a script "
               "or a subagent. Leave this step and tell the user that the rule stopped it.")
NEEDS_CONFIRMATION = "This action requires confirmation."


@dataclass
class PermissionContext:
    mode: str = "default"
    allow_rules: list[str] = field(default_factory=list)
    deny_rules: list[str] = field(default_factory=list)
    ask_rules: list[str] = field(default_factory=list)
    additional_working_directories: list[Path] = field(default_factory=list)
    avoid_permission_prompts: bool = False
    pre_plan_mode: str | None = None
    denial_count: int = 0
    read_roots: list[Path] = field(default_factory=list)
    write_roots: list[Path] = field(default_factory=list)
    # Folders whose rules hold here as well: a session the agent started in a folder of its project keeps to what
    # is closed there, by the paths as they are written from there.
    rule_roots: list[Path] = field(default_factory=list)
    above: "PermissionContext | None" = field(default=None, repr=False, compare=False)  # whose subagent this is

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"Unknown permission mode: {self.mode}")

    def for_worker(self, mode: str | None = None) -> "PermissionContext":
        chosen = mode or self.mode
        # Definitions may only narrow inherited permissions. In particular,
        # acceptEdits is an elevation from default just like bypassPermissions.
        if chosen not in _ORDER:
            raise ValueError(f"Unknown permission mode: {chosen}")
        if _ORDER[chosen] > _ORDER[self.mode]:
            chosen = self.mode
        # The rules are the very lists of the agent above: a rule the user adds or takes back while the subagent
        # works holds from its next call on.
        return PermissionContext(chosen, self.allow_rules, self.deny_rules, self.ask_rules,
                                 list(self.additional_working_directories), True, read_roots=list(self.read_roots),
                                 write_roots=list(self.write_roots), rule_roots=self.rule_roots, above=self)


_ORDER = {"plan": 0, "default": 1, "acceptEdits": 2, "bypassPermissions": 3}


def _mode_now(context) -> str:
    """A subagent's mode is its own, or the stricter one its agent was put into since."""
    own, above = context.__dict__.get("_mode", "default"), context.__dict__.get("above")
    return own if above is None else min(own, above.mode, key=lambda mode: _ORDER.get(mode, 0))


PermissionContext.mode = property(_mode_now, lambda context, mode: context.__dict__.__setitem__("_mode", mode))


class UsersWord(str):
    """Why a card is shown when it is the user who asked for it, by a rule or a hook of theirs: no mode answers such
    a card, and no other agent."""


@dataclass(frozen=True)
class PermissionDecision:
    behavior: str
    reason: str = ""
    updated_input: dict[str, Any] | None = None
    explicit: bool = False


_context: ContextVar[PermissionContext | None] = ContextVar("agent_permissions", default=None)
_grants: ContextVar[tuple] = ContextVar("agent_permission_grants", default=())
_default_context = PermissionContext()
_lock = threading.RLock()
_file_call: ContextVar[dict | None] = ContextVar("file_access_call", default=None)


def file_access_call(function):
    """One-time path grants belong to one tool invocation, including its child reads."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _file_call.set({"name": function.__name__, "read": [], "write": []})
        try:
            return function(*args, **kwargs)
        finally:
            _file_call.reset(token)
    return wrapped


def grant_path_access(path: str | Path, operation: str = "read") -> None:
    root = Path(path).expanduser().resolve()
    context = get_permission_context()
    roots = context.write_roots if operation == "write" else context.read_roots
    with _lock:
        if root not in roots:
            roots.append(root)


def _contains(target, root):
    return target == root or target.is_relative_to(root)


def get_permission_context() -> PermissionContext:
    return _context.get() or _default_context


@contextmanager
def isolated_permissions(context: PermissionContext):
    token = _context.set(context)
    grants = _grants.set(())
    try:
        yield context
    finally:
        _grants.reset(grants)
        _context.reset(token)


@contextmanager
def permission_granted(name: str, arguments: dict[str, Any]):
    token = _grants.set(_grants.get() + ((name, dict(arguments)),))
    try:
        yield
    finally:
        _grants.reset(token)


def is_call_granted(name: str, arguments: dict[str, Any]) -> bool:
    return any(tool == name and all(arguments.get(k) == v for k, v in inputs.items())
               for tool, inputs in _grants.get())


def _split_rule(rule: str) -> tuple[str, str | None]:
    match = re.fullmatch(r"\s*([^()]+?)(?:\((.*)\))?\s*", str(rule), re.S)
    if not match:
        raise ValueError(f"Invalid permission rule: {rule}")
    name, pattern = match.group(1).strip(), match.group(2)
    return _ALIASES.get(name, name), pattern


def _name_matches(pattern: str, name: str) -> bool:
    from agent_sim.core.tool_meta import names_of

    return any(fnmatchcase(candidate, pattern) or
               (pattern.startswith("mcp__") and candidate.startswith(pattern + "__"))
               for candidate in names_of(name))


def _patch_paths(patch: str) -> list[str]:
    """Every file a patch names: the old and new side of each file, renames, the other patch forms."""
    found = []
    for line in str(patch).replace("\r\n", "\n").split("\n"):
        if line.startswith("diff --git "):
            found.extend(part[2:] if part.startswith(("a/", "b/")) else part for part in line[11:].split(" ", 1))
        elif line.startswith(("--- ", "+++ ")):
            value = line[4:].split("\t")[0].strip()
            if value not in ("/dev/null", "null", ""):
                found.append(value[2:] if value.startswith(("a/", "b/")) else value)
        else:
            match = re.match(r"(?:\*\*\* (?:Update|Add|Delete) File:|\*\*\* Move to:|rename from|rename to|copy from|copy to)\s*(.+)", line)
            if match:
                found.append(match.group(1).strip())
    return list(dict.fromkeys(path for path in found if path))


def call_paths(name: str, arguments: dict[str, Any]) -> list[str]:
    """The files and folders a call names: its path arguments, and for a patch every file inside it."""
    paths = [str(arguments[key]) for key in _PATH_KEYS if arguments.get(key) not in (None, "")]
    if name == "apply_patch":
        paths.extend(_patch_paths(arguments.get("patch", "")))
    return list(dict.fromkeys(paths))


def _same_kind(rule_tool: str, name: str) -> bool:
    """Whether a deny or ask written for rule_tool covers name too. Allow rules never widen this way:
    an allow for reading must not let a file be written, nor an allow for edits let one be deleted."""
    return (rule_tool in _WRITE_TOOLS and (name in _WRITE_TOOLS or name == "ssh_download_file")) or \
        (rule_tool in _READ_TOOLS and (name in _READ_TOOLS or name in _WRITE_TOOLS or name in _SENT))


# Tools that carry a file off this computer or bring one to it, with the argument that names it here.
_SENT = {"ssh_upload_file": "local_path", "ssh_download_file": "local_path"}


def _copied(name: str, arguments: dict[str, Any]) -> list[tuple[bool, str]]:
    """The files of this computer that machine_copy reads or writes: (whether it writes, the path)."""
    from agent_sim.core.tool_meta import get_tool_meta
    own = get_tool_meta(name).original or re.sub(r"_\d+$", "", name.rsplit("__", 1)[-1])
    if own != "machine_copy":
        return []
    path, to, target = str(arguments.get("path") or "."), arguments.get("to"), str(arguments.get("to_path") or ".")
    found = []
    if str(arguments.get("source") or "").strip().casefold() == "local":
        found.append((False, path))
    machines = to if isinstance(to, (list, tuple)) else re.split(r"[,\s]+", str(to or ""))
    if any(str(one).strip().casefold() == "local" for one in machines):
        # With / at its end to_path is the folder for the copy, else the copy itself.
        found.append((True, target + re.split(r"[\\/]", path.rstrip("\\/"))[-1] if target.endswith(("/", "\\")) else target))
    return found


def remote_path(text) -> bool:
    """A path that names another computer: \\\\host\\share, //host/share, \\\\?\\UNC\\host\\share, or the
    \\\\.\\ device space. Even resolving one makes Windows contact the host and offer the user's login
    (NTLM), and the host learns whatever the model put in the name, so such a path is refused before
    anything touches it."""
    drive = PureWindowsPath(str(text)).drive
    return drive.startswith(("\\\\", "//")) and not re.fullmatch(r"[\\/]{2}[?.][\\/][A-Za-z]:", drive)


def _said_plainly(text: str) -> str:
    r"""A path without the ways of writing it that hide which file it is: \\?\C:\x, this computer's own share of a
    disk, /c/x and /mnt/c/x of the other shells, file:///, a stream of the file (name::$DATA), the dots and spaces
    Windows drops. Only a deny or an ask reads a path so: it may hold for too much, never let more through."""
    if re.match(r"(?i)file:/", text):
        text = "/" + unquote(re.sub(r"(?i)^file:/+(?:localhost/+)?", "", text))
        text = re.sub(r"^/([A-Za-z]):", r"\1:", text)
    if os.name != "nt":
        return text
    text = text.replace("\\", "/")
    text = re.sub(r"(?i)^//[?.]/(?:(UNC/)|(?=[a-z]:))", lambda match: "//" if match.group(1) else "", text)
    share = re.match(r"^//([^/]+)/([A-Za-z])\$(?=/|$)", text)
    if share and share.group(1).casefold() in _own_names():
        text = share.group(2) + ":" + (text[share.end():] or "/")
    text = re.sub(r"(?i)^/(?:mnt/|cygdrive/)?([a-z])/", r"\1:/", text)  # not /f alone: that is a switch, as in del /f
    drive, rest = os.path.splitdrive(text)
    return drive + "/".join(part if part in (".", "..") else part.split(":")[0].rstrip(". ") for part in rest.split("/"))


@lru_cache(maxsize=1)
def _own_names() -> frozenset:
    return frozenset({"localhost", "127.0.0.1", "0--1.ipv6-literal.net", socket.gethostname().casefold()})


def _whole_path(target) -> str:
    text = Path(target).as_posix()
    return re.sub(r"^//[?.]/(?=[A-Za-z]:)", "", text) if os.name == "nt" else text


def _under(name: str, folder: str) -> bool:
    return name == folder or name.startswith(folder.rstrip("/") + "/")


# Names that differ in case only are one file on Windows, and on a Mac as its disks come. There one may be made that
# tells them apart, so an allow keeps to the case it is written in.
ANY_CASE, ALLOW_ANY_CASE = os.name == "nt" or sys.platform == "darwin", os.name == "nt"


def _cased(text: str) -> str:
    if not ANY_CASE:
        return text
    # A Mac also takes a letter with its mark for the same whether it is one sign or two.
    return text.casefold() if ALLOW_ANY_CASE else unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


@dataclass(frozen=True)
class _Names:
    """What a path may be called in a rule: near, as it was written and from the project's folder; whole, from the
    disk's root, with every ".." followed, by its words and where it leads (so a link is held by a rule about
    either end)."""
    near: tuple = ()
    whole: tuple = ()
    leads: str = ""  # where it leads, in its own letters


def _path_names(path, roots) -> _Names:
    """roots: the project's folder, then the others the rules are read from (PermissionContext.rule_roots)."""
    text, root = str(path), roots[0] if roots else None
    near, whole = [], []
    for written in dict.fromkeys((text, _said_plainly(text))):
        near.append(written.replace("\\", "/"))
        if root is None or remote_path(written):
            continue
        try:
            target = root / Path(written).expanduser()  # an absolute path stays what it is
            for lead in (os.path.normpath, Path.resolve):
                one = Path(_whole_path(lead(target)))
                whole.append(one.as_posix())
                near += [one.relative_to(folder).as_posix() for folder in roots if one.is_relative_to(folder)]
        except (OSError, ValueError, RuntimeError):
            pass
    return _Names(tuple(dict.fromkeys(map(_cased, near))), tuple(dict.fromkeys(map(_cased, whole))), whole[-1] if whole else "")


@lru_cache(maxsize=1024)
def _glob(text: str):
    return re.compile(translate(text))


def _both_ways(text: str) -> list[str]:
    """Brackets are a choice of letters (*.[ch]) and also simply the name of a folder (app/[id]/page.tsx)."""
    return [text, text.replace("[", "[[]")] if "[" in text else [text]


def _is_whole(text: str) -> bool:
    return bool(re.match(r"/|[A-Za-z]:", text))


def _heads(pattern: str) -> list[tuple[str, str]]:
    """A pattern as the folder it names and the rest: app/[id]/*.ts is app and [id]/*.ts, and app/[id] and *.ts.
    One without a wildcard is all folder; one that begins with a wildcard names none."""
    found = []
    for signs in ("*?[", "*?") if "[" in pattern else ("*?",):
        first = next((at for at, sign in enumerate(pattern) if sign in signs), None)
        if first is None:
            found.append((pattern, ""))
        elif "/" in pattern[:first]:
            cut = pattern.rindex("/", 0, first)
            head = pattern[:cut]
            found.append((head + "/" if not head or head.endswith(":") else head, pattern[cut + 1:]))
    return found


@dataclass(frozen=True)
class _Pattern:
    """A deny or ask rule's pattern, ready to be held against _Names."""
    near: tuple     # what the names from the project's folder are held against
    whole: tuple    # and the whole paths: *work* must not hold for every file of a project in a folder called work
    folders: tuple  # (near, whole) of the folder in private/* or src/*.key, for a command that names it
    places: tuple   # the whole paths of what is closed, where the words of the rule say it all
    loose: bool     # they do not (*.env, src/*.key): which files it is about, only the disk knows

    def fits(self, names: _Names) -> bool:
        return any(rule.match(name) for name in names.near for rule in self.near) or \
            any(rule.match(name) for name in names.whole for rule in self.whole)

    def names_folder(self, names: _Names) -> bool:
        near, whole = self.folders
        return any(name in near for name in names.near) or any(name in whole for name in names.whole)

    def is_inside(self, names: _Names, look: _Look, rule: str) -> bool:
        """Whether something the rule closes lies in this folder: with the folder it would go too. A folder too large
        to look through is kept in look.unsure: it takes the user's word."""
        if any(_under(place, name) for place in self.places for name in names.whole):
            return True
        if not self.loose or not names.whole:
            return False
        found, all_seen = look.files_in(names.leads)
        roots = [one for one in (_cased(root.as_posix()) for root in look.roots) if _under(_cased(names.leads), one)]
        for path in found:
            path = _cased(path)
            if self.fits(_Names(tuple(path[len(root):].lstrip("/") for root in roots) or (path,), (path,))):
                return True
        if not all_seen:
            look.unsure = look.unsure or (rule, names.near[0])
        return False


def _moment() -> int:
    return int(time.monotonic() / 2)


# Links and folders change while the agent works, so what the disk said is kept for a moment only: a search asks
# about the same few rules for every file it comes to.
@lru_cache(maxsize=256)
def _pattern(pattern: str, roots: tuple, _now: int) -> _Pattern:
    text = pattern.replace("\\", "/")
    if text.startswith("~"):
        texts = [text, os.path.expanduser(text).replace("\\", "/")]
    else:
        texts = [text]
    texts += [short for one in list(texts) if (short := re.sub(r"(^|/)(?:\*\*/)+", r"\1", one)) and short not in texts]
    near, whole, folders, places, loose = [], [], ([], []), [], False
    for one in texts:
        near += _both_ways(one)
        if _is_whole(one):
            whole += _both_ways(one)
        if one.startswith("~"):
            continue  # the home folder is in its other reading
        heads = _heads(_said_plainly(one) if _is_whole(one) or one.lower().startswith("file:") else one)
        loose = loose or not heads
        for head, rest in heads:
            every = not rest.strip("*/")  # private/*, private/**, or private alone
            loose = loose or not every
            if remote_path(head):
                continue
            found = []
            for root in roots:
                target = Path(root) / head
                found.append((root, Path(os.path.normpath(target))))
                try:
                    found.append((root, target.resolve()))
                except (OSError, ValueError, RuntimeError):
                    pass
            for root, folder in dict.fromkeys((root, _whole_path(lead)) for root, lead in found):
                named = folder.replace("[", "[[]")
                inside = _under(_cased(folder), _cased(root))
                short = folder[len(root):].lstrip("/") or "."
                # "." or C:/work written alone names the project itself: that is not a wish to close all of it.
                deep = not rest and not _under(_cased(root), _cased(folder))
                ends = ["/" + way for way in _both_ways(rest)] if rest else []
                ends += ([""] if every else []) + (["/*"] if deep else [])
                for end in ends:
                    whole.append(named.rstrip("/") + end if end else named)
                    if inside and short != ".":
                        near.append(short.replace("[", "[[]") + end)
                folders[1].append(_cased(folder))
                if inside and short != ".":
                    folders[0].append(_cased(short))
                if every:
                    places.append(_cased(folder))
    return _Pattern(tuple(map(_glob, dict.fromkeys(map(_cased, near)))), tuple(map(_glob, dict.fromkeys(map(_cased, whole)))),
                    tuple(map(frozenset, folders)), tuple(dict.fromkeys(places)), loose)


LOOKED_THROUGH, LOOKED_FOR = 100_000, 2.0  # files and seconds


def _files_in(folder: str) -> tuple[list, bool]:
    """Everything in a folder, links not followed; False when it was too much to see it all."""
    found, left, until = [], [folder], time.monotonic() + LOOKED_FOR
    while left:
        try:
            with os.scandir(left.pop()) as rows:
                for row in rows:
                    found.append(row.path.replace("\\", "/"))
                    if row.is_dir(follow_symlinks=False) and not getattr(row, "is_junction", bool)():
                        left.append(row.path)
        except (NotADirectoryError, FileNotFoundError):
            continue
        except OSError:
            return found, False
        if len(found) > LOOKED_THROUGH or time.monotonic() > until:
            return found, False
    return found, True


class _Look:
    """One check: what it asks the disk is asked once for all the rules, and nothing is kept for the next one."""

    def __init__(self):
        self.names, self.files, self.commands, self.unsure = {}, {}, {}, None
        try:
            from agent_sim.core.config import get_files_base_path
            self.root = get_files_base_path().resolve()
            self.roots = tuple(dict.fromkeys([self.root, *(Path(folder).resolve() for folder in get_permission_context().rule_roots)]))
        except (OSError, ValueError, RuntimeError):
            self.root, self.roots = None, ()

    def names_of(self, path) -> _Names:
        path = str(path)
        if path not in self.names:
            self.names[path] = _path_names(path, self.roots)
        return self.names[path]

    def pattern(self, pattern: str) -> _Pattern:
        return _pattern(pattern, tuple(root.as_posix() for root in self.roots), _moment())

    def commands_of(self, command: str) -> list:
        if command not in self.commands:
            self.commands[command] = simple_commands(command)
        return self.commands[command]

    def files_in(self, folder: str) -> tuple[list, bool]:
        if folder not in self.files:
            self.files[folder] = _files_in(folder)
        return self.files[folder]


def _path_allowed(path, pattern: str) -> bool:
    """Whether an allow rule covers a path: by its words, and where it leads as well. src/* says nothing about
    private/ behind a link in src, nor about "src/../.env", which only begins like it."""
    if remote_path(path):
        return False
    try:
        from agent_sim.core.config import get_files_base_path
        root = get_files_base_path().resolve()
        target = root / Path(path).expanduser()
        leads = target.resolve()
        value, words = str(path).replace("\\", "/"), Path(os.path.normpath(target))
        pattern = pattern.replace("\\", "/")
        texts = [pattern, os.path.expanduser(pattern).replace("\\", "/")] if pattern.startswith("~") else [pattern]

        def called(one):
            return one.relative_to(root).as_posix() if one.is_relative_to(root) else ""

        def said(text):
            return text.casefold() if ALLOW_ANY_CASE else text

        def fits(names, whole, among):
            return any(_glob(said(way)).match(said(name)) for text in among for way in _both_ways(text)
                       for name in ([*names, whole] if _is_whole(text) else names) if name)
        if not fits([*([] if ".." in value.split("/") else [value]), called(words)], words.as_posix(), texts):
            return False
        # The folder the rule names may be a link itself: allowed is what is behind that one.
        behind = [f"{(root / head).resolve().as_posix().rstrip('/')}/{rest}".rstrip("/")
                  for text in texts for head, rest in _heads(text) if not remote_path(head)]
        real = [called(leads) or leads.as_posix(), leads.as_posix() if _is_whole(value) else ""]
        return fits(real, leads.as_posix(), [*texts, *behind])
    except (OSError, ValueError, RuntimeError):
        return False


def same_command(arguments: dict[str, Any]) -> str:
    """A command as it stands, with its folder and its environment, for a rule that allows it and no other: run_command(=…). It is for a line
    that no pattern can hold for (allow_segments): one with brackets, a substitution, a redirect into a file."""
    told = [str(arguments.get("cmd_command", arguments.get("command", ""))).strip(), str(arguments.get("cwd") or "").strip(), arguments.get("env") or {}]
    return "=" + hashlib.sha256(json.dumps(told, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8", "surrogatepass")).hexdigest()


def rule_matches(rule: str, name: str, arguments: dict[str, Any], *, for_allow: bool = False, look: _Look | None = None) -> bool:
    tool, pattern = _split_rule(rule)
    if not for_allow and pattern is not None and name != "run_command" and _same_kind(tool, name):
        if not pattern.strip("*"):
            return True  # any file: a call that names none (list_directory) is about the whole project
        sent = arguments.get(_SENT[name]) if name in _SENT else None
        paths = [str(sent)] if sent else call_paths(name, arguments)
        if paths:
            # A deny or ask holds when any file the call touches matches; with a folder goes all that is in it.
            look = look or _Look()
            closed = look.pattern(pattern)
            return any(closed.fits(names) or (name == "delete_file" and closed.is_inside(names, look, rule))
                       for names in map(look.names_of, paths))
    for writes, path in [] if for_allow or pattern is None else _copied(name, arguments):
        if tool in _READ_TOOLS or writes and tool in _WRITE_TOOLS:
            if not pattern.strip("*"):
                return True
            look = look or _Look()
            closed, names = look.pattern(pattern), look.names_of(path)
            if closed.fits(names) or closed.is_inside(names, look, rule):
                return True
    # A rule about a command (with a pattern) holds in the console too; switching run_command off
    # altogether leaves the console tool, which has its own switch, as it is.
    if not (_name_matches(tool, name) or (pattern is not None and tool == "run_command" and name in _COMMAND_TOOLS)):
        return False
    if pattern is None:
        return True
    if name in _COMMAND_TOOLS:
        if for_allow and pattern == _ONLY_LOOKS:
            return looks_only(name, arguments)
        if for_allow and pattern.startswith("="):
            return pattern == same_command(arguments)
        command = str(arguments.get("cmd_command", arguments.get("command", ""))).strip()
        # A command-prefix allow rule is not a shell parser: what it does not read is no implicit consent.
        segments = allow_segments(command) if for_allow else [s.strip() for s in re.split(r"[;|&\r\n]+", command) if s.strip()]
        if not segments:
            return False
        any_case = ALLOW_ANY_CASE if for_allow else ANY_CASE

        def fits(text, rule):
            return fnmatchcase(text.casefold(), rule.casefold()) if any_case else fnmatchcase(text, rule)
        if for_allow:
            return all(fits(segment, pattern) for segment in segments)
        # A deny or an ask is about what is run, however it is written: "git  push", git.exe push, cmd /c "git push".
        look = look or _Look()
        return any(fits(segment, pattern) for segment in segments) or any(
            fits(said, rule) for rule in _plain_rule(pattern) for said in look.commands_of(command))
    paths = call_paths(name, arguments)
    if paths:
        if for_allow:
            return all(_path_allowed(path, pattern) for path in paths)
        look = look or _Look()
        return any(look.pattern(pattern).fits(look.names_of(path)) for path in paths)
    if not for_allow and arguments.get(_SENT.get(name)):  # ssh_upload_file(private/*)
        look = look or _Look()
        if look.pattern(pattern).fits(look.names_of(arguments[_SENT[name]])):
            return True
    return fnmatchcase(json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str), pattern)


def _looking(name: str, arguments: dict[str, Any]) -> list[bool]:
    """For each command of the line whether it only looks. In the chat's console nobody can tell where it stands."""
    if name != "run_command":
        return []
    from agent_sim.core.config import get_files_base_path
    from agent_sim.core.only_looks import parts
    base = get_files_base_path()
    return parts(arguments, base, [base, *get_permission_context().additional_working_directories])


def looks_only(name: str, arguments: dict[str, Any]) -> bool:
    """Whether the rule for commands that only look would let this call run."""
    return all(_looking(name, arguments) or [False])


def allowing(rules, name: str, arguments: dict[str, Any]) -> list[str]:
    """The rules that allow this call: one, or for a line of several commands one for each of them. []: they do not."""
    for rule in rules:
        if rule_matches(rule, name, arguments, for_allow=True):
            return [rule]
    if name not in _COMMAND_TOOLS or not rules:
        return []
    parts = allow_segments(str(arguments.get("cmd_command", arguments.get("command", "")))) or []
    looks = f"run_command({_ONLY_LOOKS})"
    looking = _looking(name, arguments) if looks in rules else []  # read as one line: a command before may have changed the folder
    held = [looks if n < len(looking) and looking[n] else
            next((rule for rule in rules if rule != looks and rule_matches(rule, name, {"cmd_command": part}, for_allow=True)), None) for n, part in enumerate(parts)]
    return list(dict.fromkeys(held)) if held and None not in held else []


@lru_cache(maxsize=512)
def _plain_rule(pattern: str) -> tuple:
    """A rule's pattern as it is, and with its program said plainly too: git.exe  push* as git push*."""
    words = pattern.replace('"', "").replace("'", "").split()
    words = words[1:] if words[:1] == ["&"] else words
    if not words:
        return (pattern,)
    # "git.exe*" keeps its star: only what is before it is the program.
    name, star = (words[0][:-1], "*") if words[0].endswith("*") and len(words) == 1 else (words[0], "")
    return tuple(dict.fromkeys((pattern, " ".join([program_name(name) + star, *words[1:]]))))


def _command_words(command: str) -> list[str]:
    """What a command line names, word by word: quoted pieces whole, the rest cut at spaces and the
    shell's own signs, and the value of -Name:value and --name=value on its own."""
    words = []
    for double, single, bare in re.findall(r'"([^"]*)"|\'([^\']*)\'|([^\s;|&<>()=,`"\']+)', str(command)):
        word = double or single or bare
        named = re.fullmatch(r"-{1,2}[A-Za-z][\w-]*:(.+)", word)
        word = (named.group(1) if named else word).strip()
        if word and not word.startswith("-"):
            words.append(word)
    return list(dict.fromkeys(words))[:400]


_TAKES_AWAY = re.compile(r"(?:.*[\\/])?(rm|rmdir|rd|del|erase|ri|remove-item|unlink|shred)(?:\.exe)?$", re.I)
_GOES = re.compile(r"(?:cd|chdir|pushd|sl|set-location|push-location)$", re.I)
_MOVES = re.compile(r"(?:.*[\\/])?(mv|move|mi|move-item|ren|rename|rni|rename-item)(?:\.exe)?$", re.I)


def _from_its_folder(command: str, cwd) -> tuple[list[str], list[str]]:
    """The words of a command line as paths from the folder it runs in (its cwd, then each cd in it), where that is
    not the project's; and the files and folders it deletes, moves or renames."""
    folder, words, gone = str(cwd or ""), [], []

    def placed(word):
        return os.path.join(folder, word) if folder and not _is_whole(word.replace("\\", "/")) and word[0] not in "\\~" else word
    for segment in re.split(r"[;|&\r\n]+", str(command)):
        parts = _command_words(segment)
        if folder:
            words += map(placed, parts)
        for at, word in enumerate(parts):
            rest = parts[at + 1:]
            if rest and _GOES.match(word):
                folder = placed(rest[-1])  # cd /d D:\x
                break
            moves = _MOVES.match(word)
            if moves or _TAKES_AWAY.match(word):
                # "rm -rf *" and "rm -rf build/*" empty the folder; where something is moved to does not go.
                gone += [placed(re.sub(r"(^|[\\/])\*+(?:\.\*)?$", r"\1.", one)) for one in (rest[:-1] if moves and len(rest) > 1 else rest)]
                break
    return words, list(dict.fromkeys(gone))


# What a launcher is told to do is no path: the build of "npm run build", "make build", "docker build x". Only the word
# right after the program (and after npm's run), and only one with no slash or dot in it; all others are read as paths.
_TOLD = re.compile(r"""((?:^|[;|&(\r\n])\s*(?:[^\s;|&()"']*[\\/])?(?:(?:npm|pnpm|yarn|bun)(?:\.(?:exe|cmd|ps1))?(?:[ \t]+run(?=[ \t]))?"""
                   r"""|(?:make|cargo|dotnet|gradlew?|mvnw?|go|docker|git)(?:\.(?:exe|cmd|bat))?)[ \t]+)[\w:@+-]+(?=\s|[;|&)]|$)""", re.I)


def _read_as_command(command: str, cwd) -> tuple[list[str], list[str]]:
    """The words of a command line that may be paths, and what it deletes, moves or renames."""
    words = _command_words(_TOLD.sub(r"\1", command))
    if cwd not in (None, ""):
        words.append(str(cwd))
    more, gone = _from_its_folder(command, cwd)
    return list(dict.fromkeys([*words, *more])), gone


# Servers whose tools work on the user's other machines: a path there is no file of this computer. The host names them.
ELSEWHERE: set[str] = set()
# Tools of the app that take a folder or a script by one argument.
_GIVEN = {"session_mcp": "script", "start_session": "folder", "finding_save": "evidence_file"}
_PATH_KEY = re.compile(r"path|file|dir|folder|source|dest|cwd|root", re.I)
_COMMAND_KEYS = {"command", "commands", "cmd", "script", "shell", "code", "exec", "input", "args", "argv", "arguments"}


def _strings(value, key: str = "", is_path: bool = False, is_command: bool = False):
    """(text, whether its key says it is a path, whether it says it is a command) of every text in a call's arguments."""
    if isinstance(value, str):
        yield value, is_path, is_command
        return
    value = value.model_dump() if hasattr(value, "model_dump") else value
    if isinstance(value, dict):
        for name, one in value.items():
            name = str(name)
            if re.search(r"[\\/.]", name):
                yield name, False, False  # {"src/a.txt": "its new text"}
            said = set(re.findall(r"[a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower()))
            yield from _strings(one, name, is_path or bool(_PATH_KEY.search(name)), is_command or bool(said & _COMMAND_KEYS))
    elif isinstance(value, (list, tuple, set)):
        for one in value:
            yield from _strings(one, key, is_path, is_command)


def _named_in_call(name: str, arguments: dict[str, Any], look: _Look) -> tuple[list, list, list]:
    """What a tool of somebody else's (an MCP server's, the browser's) is given: (texts that name a file, each with
    whether the file is there or the argument is one for a path; words of commands; what these commands take away)."""
    from agent_sim.core.tool_meta import get_tool_meta
    meta = get_tool_meta(name)
    if name in _GIVEN:
        return [(str(given), False)] if (given := arguments.get(_GIVEN[name])) else [], [], []
    if not (meta.is_mcp or name.startswith("browser_")) or meta.server in ELSEWHERE:
        return [], [], []

    def there(text):
        try:
            return look.root is not None and not remote_path(text) and (look.root / Path(_said_plainly(text)).expanduser()).exists()
        except (OSError, ValueError, RuntimeError):
            return False
    named, words, gone = {}, [], []
    for text, is_path, is_command in _strings(arguments):
        if is_command and len(text) < 100_000:
            more, away = _read_as_command(text, arguments.get("cwd"))
            words, gone = words + more, gone + away
        for line in text.splitlines()[:200] if is_path else [text]:
            line = re.sub(r"(?i)^view-source:", "", line.strip().strip("\"'").strip())
            if not line or len(line) > 4000 or "\n" in line or re.match(r"(?i)(?!file:)[a-z][a-z0-9+.-]+://", line):
                continue
            marked = bool(re.search(r"[\\/.]", line))
            # "build" in a search, or a sentence that ends in ".env", names no file; a name with spaces may.
            if is_path or marked and (not re.search(r"\s", line) or there(line)):
                named[line] = named.get(line) or is_path and marked or there(line)
    return list(named.items()), list(dict.fromkeys(words)), gone


def command_path_rule(name: str, arguments: dict[str, Any], look: _Look | None = None) -> tuple[str, str, str] | None:
    """A rule about files that a command line, or a call to somebody else's tool, runs into: (behavior, rule, the word
    that matched).

    Rules written for file tools say nothing to a shell, so "never write private/*" used to stop
    write_file and let `Set-Content private/x` through once commands were allowed. A command is
    not parsed as a program: every word of it is tried as a path. A command that names a file or
    folder nobody may read is refused; one that names a file nobody may change is asked about (it
    may only read it), whatever else allows commands. So with the tools of MCP servers: what they
    do with a file they are given is not known here."""
    context = get_permission_context()
    if not (context.deny_rules or context.ask_rules):
        return None
    look = look or _Look()
    if name in _COMMAND_TOOLS:
        given = []
        words, gone = _read_as_command(str(arguments.get("cmd_command", arguments.get("command", ""))), arguments.get("cwd"))
    else:
        given, words, gone = _named_in_call(name, arguments, look)
    if not (given or words or gone):
        return None
    found, names = None, {}  # each word as the paths it may name, worked out once
    gone = [look.names_of(word) for word in gone]
    for behavior, rules in (("deny", context.deny_rules), ("ask", context.ask_rules)):
        for rule in rules:
            tool, pattern = _split_rule(rule)
            if pattern is None or not (tool in _READ_TOOLS or tool in _WRITE_TOOLS):
                continue
            if pattern.strip("*"):
                closed = look.pattern(pattern)
                word = next((text for text, _is_file in given if closed.fits(look.names_of(text))), None)
            else:
                word = next((text for text, is_file in given if is_file), None)  # any file
            if word is None and pattern not in ("", "*"):
                closed = look.pattern(pattern)
                for word in words:
                    if word not in names:
                        called = look.names_of(word)
                        # "git" and "status" are not files of the project: a rule about its whole path is not about them.
                        names[word] = _Names(tuple(name.rstrip("/") or name for name in called.near),
                                             called.whole if re.search(r"[\\/.~]", word) else ())
                    if closed.fits(names[word]) or closed.names_folder(names[word]):
                        break
                else:
                    word = next((one.near[0] for one in gone if closed.is_inside(one, look, rule)), None)
            if word is None:
                continue
            if behavior == "deny" and tool in _READ_TOOLS:
                return "deny", rule, word
            found = found or ("ask", rule, word)
    return found


# A host program's own word on a file (Workroom Agent's locks): check(path) gives the reason it is
# closed to the agent, or "". It holds for every tool that opens a file here, whatever the rules allow.
# add(content) does what the host itself agreed with the user for this very write_file (lines put into a closed file) and
# gives the tool's answer; None for any other call.
CLOSED = {"check": None, "add": None}


def closed_reason(path) -> str:
    return str(CLOSED["check"](path) or "") if CLOSED["check"] is not None else ""


def closed_add(content) -> str | None:
    return CLOSED["add"](content) if CLOSED.get("add") is not None else None


def path_is_blocked(path, operation: str = "read") -> bool:
    """Whether a deny or ask rule of the user's covers this file, for a tool that walks a folder
    (grep_search, find_files, list_directory) and must leave such files out of what it reads."""
    if closed_reason(path):
        return True
    context = get_permission_context()
    # Reading: the rules about reading. Changing: those about changing, and about reading as well.
    kinds = _READ_TOOLS if operation == "read" else _WRITE_TOOLS | _READ_TOOLS
    look = None
    for rule in (*context.deny_rules, *context.ask_rules):
        tool, pattern = _split_rule(rule)
        if pattern not in (None, "", "*") and tool in kinds:
            look = look or _Look()
            if look.pattern(pattern).fits(look.names_of(path)):
                return True
    return False


def _inside_git_folder(name: str, arguments: dict[str, Any]) -> bool:
    """A call that changes something inside a .git folder. Its config and hooks name programs git
    starts by itself (core.fsmonitor on every status, hooks on a commit), so such a change is never
    let through by acceptEdits alone: it would turn "may edit files" into "may run programs".
    A file named HEAD is the same: with a config beside it any folder is a repository to git."""
    def names_git(parts):
        return any(part.casefold() == ".git" for part in parts) or bool(parts) and parts[-1].casefold() == "head"
    for raw in call_paths(name, arguments):
        if names_git(re.split(r"[\\/]+", raw)):
            return True
        if remote_path(raw):
            continue
        try:
            from agent_sim.core.config import get_files_base_path
            root = get_files_base_path().resolve()
            target = Path(raw).expanduser()
            target = target.resolve() if target.is_absolute() else (root / target).resolve()
            # Resolved, so that "sub/../.git", a short 8.3 name or a link into .git are caught too.
            if names_git(target.parts):
                return True
        except (OSError, ValueError):
            pass
    return False


def tool_is_denied(name: str) -> bool:
    """Only blanket rules hide a schema; argument rules stay enforced at invocation."""
    for rule in get_permission_context().deny_rules:
        tool, pattern = _split_rule(rule)
        if pattern in (None, "*") and _name_matches(tool, name):
            return True
        # "Any file" for one tool that writes or reads stops them all (rule_matches).
        if pattern == "*" and _same_kind(tool, name):
            return True
    return False


def filter_denied_tools(tools):
    return [tool for tool in tools if not tool_is_denied(tool.name)]


def check_tool_permission(name: str, arguments: dict[str, Any], *, read_only: bool | None = None) -> PermissionDecision:
    context = get_permission_context()
    look = _Look() if context.deny_rules or context.ask_rules else None
    for rule in context.deny_rules:
        if rule_matches(rule, name, arguments, look=look):
            return PermissionDecision("deny", f"Denied by rule: {rule}. {RULE_STANDS}", explicit=True)
    guarded, said = command_path_rule(name, arguments, look), "command" if name in _COMMAND_TOOLS else "call"
    if guarded and guarded[0] == "deny":
        return PermissionDecision("deny", f"Denied by rule: {guarded[1]} (the {said} names {guarded[2]}). {RULE_STANDS}",
                                  explicit=True)
    if read_only is None:
        from agent_sim.core.tool_meta import get_tool_meta
        read_only = get_tool_meta(name).read_only
    # Planning may ask the user (ask_user changes nothing) and keep its own lists.
    if context.mode == "plan" and not read_only and name not in {"enter_plan_mode", "exit_plan_mode", "todo_write", "load_skill",
                                                                 "tool_search", "ask_user"}:
        return PermissionDecision("deny", "Plan mode allows reading and planning only. Approve the saved plan before making changes.", explicit=True)
    for rule in context.ask_rules:
        if rule_matches(rule, name, arguments, look=look):
            return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                      UsersWord(f"Confirmation required by rule: {rule}"), explicit=True)
    if guarded:
        # Asked even where commands are allowed (a rule, the session, full access): the rule is the user's.
        return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                  UsersWord(f"Confirmation required by rule: {guarded[1]} (the {said} names {guarded[2]})"),
                                  explicit=True)
    if look is not None and look.unsure:
        return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                  UsersWord(f"Confirmation required by rule: {look.unsure[0]} (the folder {look.unsure[1]} is too large to look "
                                            "through, and files the rule closes may be in it)"), explicit=True)
    if rules := allowing(context.allow_rules, name, arguments):
        return PermissionDecision("allow", f"Allowed by rule: {', '.join(rules)}", explicit=True)
    if read_only or is_call_granted(name, arguments):
        return PermissionDecision("allow")
    if context.mode == "acceptEdits" and name in _EDIT_TOOLS and _inside_git_folder(name, arguments):
        return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                  "A change inside .git can make git run programs, so it needs your approval.", explicit=True)
    if context.mode == "bypassPermissions" or (context.mode == "acceptEdits" and name in _EDIT_TOOLS):
        return PermissionDecision("allow", f"Allowed by mode: {context.mode}", explicit=True)
    if context.avoid_permission_prompts:
        return PermissionDecision("deny", "Background subagent cannot request permission. Add a scoped allow rule or perform the action in the parent.", explicit=True)
    return PermissionDecision("ask", NEEDS_CONFIRMATION)


evaluate_permission = check_tool_permission


def lasting_files(name: str, arguments: dict[str, Any]) -> list[str]:
    """What "Always" on the card of a change offers: this file, and all files of its folder, as rules name them from the project's folder. []: more
    than one file, one out of the project, or inside of .git."""
    from agent_sim.core.config import get_files_base_path
    paths = call_paths(name, arguments) if name in _EDIT_TOOLS - {"create_directory"} else []
    if len(paths) != 1 or remote_path(paths[0]) or _inside_git_folder(name, arguments):
        return []
    root = get_files_base_path()
    try:
        target = (root / Path(paths[0]).expanduser()).resolve()
        said = [re.sub(r"([*?\[])", r"[\1]", one) for one in (target.relative_to(root).as_posix(), target.parent.relative_to(root).as_posix())]
    except (OSError, ValueError, RuntimeError):
        return []
    return [one for one in (said[0], said[1] + "/*" if said[1] != "." else "") if one and len(one) <= 280 and _path_allowed(paths[0], one)]


def resolve_allowed_path(path: str | Path, base: str | Path | None = None, *, operation: str = "read") -> Path:
    from agent_sim.core.config import get_files_base_path, get_settings

    if operation not in {"read", "write"}:
        raise ValueError("Path operation must be read or write")
    settings = get_settings()
    root = Path(base) if base is not None else get_files_base_path()
    root = root.expanduser().resolve()
    if remote_path(path):
        raise PermissionError(f"Access denied: '{path}' is on another computer; network shares are not opened.")
    raw = Path(path).expanduser()
    target = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
    closed = closed_reason(raw if raw.is_absolute() else root / raw)
    if closed:
        raise PermissionError(closed)
    if not getattr(settings, "files_sandbox_enabled", True) and getattr(settings, "external_access_mode", "ask") != "deny":
        return target
    from agent_sim.core.tool_results import get_session_dir
    context, current = get_permission_context(), _file_call.get()
    roots = [root, get_session_dir().resolve(),
             *(Path(p).expanduser().resolve() for p in context.additional_working_directories),
             *context.write_roots]
    if operation == "read":
        roots.extend(context.read_roots)
    if current:
        roots.extend(current["write"])
        if operation == "read":
            roots.extend(current["read"])
    if not any(_contains(target, allowed) for allowed in roots):
        from agent_sim.core.external_access import has_external_access, allow_external_access
        from agent_sim.core.tool_control import _current_tool_call
        call = _current_tool_call.get()
        tool_name = current["name"] if current else getattr(call, "name", "file_access")
        policy = getattr(settings, "external_access_mode", "ask")
        if policy == "deny":
            raise PermissionError(f"Access denied: external_access_mode=deny; '{target}' is outside allowed working directories.")
        if policy == "allow" or has_external_access(tool_name, operation):
            return target
        from agent_sim.core.confirmation import CONFIRMATION_INTERACTIVE
        if context.avoid_permission_prompts or not CONFIRMATION_INTERACTIVE:
            raise PermissionError(f"Access denied: '{target}' is outside allowed working directories; a background agent cannot request access.")
        from agent_sim.core.confirmation import confirm_action, denial_message
        from agent_sim.core.i18n import t
        operation_label = t("external.write" if operation == "write" else "external.read")
        def allowed():
            return has_external_access(tool_name, operation)
        decision = confirm_action(
            t("external.question", operation=operation_label, path=target, tool=tool_name, root=root),
            title=t("external.title", operation=operation_label), default=False,
            color="magenta" if operation == "write" else "cyan",
            prompt_kind="path_write_confirm" if operation == "write" else "path_read_confirm",
            is_allowed=allowed, allow_session=lambda: allow_external_access(tool_name, operation),
            session_scope=t("external.scope", tool=tool_name, operation=operation_label))
        if not decision:
            raise PermissionError(denial_message(decision, f"Access denied: '{target}' is outside allowed working directories."))
        if current:
            # A directory permission covers a traversal in this invocation only.
            current[operation].append(target)
    return target


resolve_file_path = resolve_allowed_path


def permissions_command(argument: str) -> str:
    """Operator-only session command; never exposed as a model tool."""
    from agent_sim.core.chat_commands import system
    from agent_sim.core.i18n import t

    context = get_permission_context()
    parts = argument.strip().split(maxsplit=1)
    action = parts[0] if parts else "status"
    value = parts[1].strip() if len(parts) > 1 else ""
    with _lock:
        if action == "mode":
            if value not in MODES:
                return system(t("permissions.modes"))
            context.mode = value
        elif action in {"allow", "deny", "ask"} and value:
            try:
                _split_rule(value)
            except ValueError as exc:
                return system(t("permissions.badRule", error=exc))
            rules = getattr(context, action + "_rules")
            if value not in rules:
                rules.append(value)
        elif action == "add-dir" and value:
            path = Path(value).expanduser().resolve()
            if not path.is_dir():
                return system(t("permissions.noFolder", path=path))
            if path not in context.additional_working_directories:
                context.additional_working_directories.append(path)
        elif action == "clear":
            from agent_sim.core.external_access import clear_external_access
            try:
                clear_external_access()
            except OSError as exc:
                return system(t("permissions.clearFailed", error=exc))
            context.allow_rules.clear()
            context.deny_rules.clear()
            context.ask_rules.clear()
            context.read_roots.clear()
            context.write_roots.clear()
        elif action != "status":
            return system(t("permissions.usage"))
    from agent_sim.core.external_access import external_access_grants
    return system(t("permissions.status", mode=context.mode, allow=context.allow_rules, deny=context.deny_rules,
                     ask=context.ask_rules, folders=[str(p) for p in context.additional_working_directories],
                     read=[str(p) for p in context.read_roots], write=[str(p) for p in context.write_roots],
                     grants=external_access_grants()))
