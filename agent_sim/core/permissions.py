"""Session permission rules, isolated worker policies and resolved file boundaries.

Rules use ``run_command(git status*)`` or ``edit_file(src/**)`` syntax.
Deny wins over ask and allow, including existing command/write allow lists.
This module gates tools and paths; it does not claim to sandbox shell programs.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path, PureWindowsPath
import re
import threading
from functools import wraps
from typing import Any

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

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"Unknown permission mode: {self.mode}")

    def for_worker(self, mode: str | None = None) -> "PermissionContext":
        chosen = mode or self.mode
        # Definitions may only narrow inherited permissions. In particular,
        # acceptEdits is an elevation from default just like bypassPermissions.
        order = {"plan": 0, "default": 1, "acceptEdits": 2, "bypassPermissions": 3}
        if chosen not in order:
            raise ValueError(f"Unknown permission mode: {chosen}")
        if order[chosen] > order[self.mode]:
            chosen = self.mode
        return PermissionContext(chosen, list(self.allow_rules), list(self.deny_rules),
                                 list(self.ask_rules), list(self.additional_working_directories), True,
                                 read_roots=list(self.read_roots), write_roots=list(self.write_roots))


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
    from agent_sim.core.tool_meta import get_tool_meta

    meta = get_tool_meta(name)
    names = [name]
    if meta.is_mcp and meta.server:
        original = name.removeprefix(meta.server + "__")
        names.append(f"mcp__{meta.server}__{original}")
    return any(fnmatchcase(candidate, pattern) or
               (pattern.startswith("mcp__") and candidate.startswith(pattern + "__"))
               for candidate in names)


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
    return (rule_tool in _WRITE_TOOLS and name in _WRITE_TOOLS) or \
        (rule_tool in _READ_TOOLS and (name in _READ_TOOLS or name in _WRITE_TOOLS))


def remote_path(text) -> bool:
    """A path that names another computer: \\\\host\\share, //host/share, \\\\?\\UNC\\host\\share, or the
    \\\\.\\ device space. Even resolving one makes Windows contact the host and offer the user's login
    (NTLM), and the host learns whatever the model put in the name, so such a path is refused before
    anything touches it."""
    drive = PureWindowsPath(str(text)).drive
    return drive.startswith(("\\\\", "//")) and not re.fullmatch(r"[\\/]{2}[?.][\\/][A-Za-z]:", drive)


def _path_names(path, for_allow: bool = False) -> tuple[list[str], list[str]]:
    """What a path may be called in a rule: as it was written and from the project's folder; and whole, from
    the disk's root, with every ".." and link followed. Taken both by its words and where it leads, so a link
    is held by a rule about either end.

    An allow rule does not read a path that has ".." as it was written: "src/../.env" begins like src/*."""
    value = str(path).replace("\\", "/")
    near = [] if for_allow and ".." in value.split("/") else [value]
    whole: list[str] = []
    if remote_path(path):
        return near, whole
    try:
        from agent_sim.core.config import get_files_base_path
        root = get_files_base_path().resolve()
        written = root / Path(path).expanduser()  # an absolute path stays what it is
        for target in (Path(os.path.normpath(written)), written.resolve()):
            whole.append(target.as_posix())
            if target.is_relative_to(root):
                near.append(target.relative_to(root).as_posix())
    except (OSError, ValueError, RuntimeError):
        pass
    return near, whole


def _pattern_fits(names: tuple[list[str], list[str]], pattern: str) -> bool:
    """Whether a rule's pattern is about a path called so (_path_names).

    A whole path is held only against a pattern that is one itself: *work* must not hold for every file of a
    project that lies in a folder called work. Brackets are a choice of letters (*.[ch]) and also simply the
    name of a folder (app/[id]/page.tsx), so a pattern is read both ways."""
    near, whole = names
    pattern = pattern.replace("\\", "/")
    patterns = [pattern]
    if pattern.startswith("~"):
        patterns.append(os.path.expanduser(pattern).replace("\\", "/"))
    for text in patterns:
        about = near + whole if re.match(r"/|[A-Za-z]:", text) else near
        texts = [text, text.replace("[", "[[]")] if "[" in text else [text]
        if os.name == "nt":
            about, texts = [name.casefold() for name in about], [item.casefold() for item in texts]
        if any(fnmatchcase(name, item) for name in about for item in texts):
            return True
    return False


def _path_matches(path, pattern: str, for_allow: bool = False) -> bool:
    return _pattern_fits(_path_names(path, for_allow), pattern)


def rule_matches(rule: str, name: str, arguments: dict[str, Any], *, for_allow: bool = False) -> bool:
    tool, pattern = _split_rule(rule)
    if not for_allow and pattern is not None and name != "run_command" and _same_kind(tool, name):
        if not pattern.strip("*"):
            return True  # any file: a call that names none (list_directory) is about the whole project
        paths = call_paths(name, arguments)
        if paths:
            # A deny or ask holds when any file the call touches matches.
            return any(_path_matches(path, pattern) for path in paths)
    # A rule about a command (with a pattern) holds in the console too; switching run_command off
    # altogether leaves the console tool, which has its own switch, as it is.
    if not (_name_matches(tool, name) or (pattern is not None and tool == "run_command" and name in _COMMAND_TOOLS)):
        return False
    if pattern is None:
        return True
    if name in _COMMAND_TOOLS:
        command = str(arguments.get("cmd_command", arguments.get("command", ""))).strip()
        # A command-prefix allow rule is not a shell parser. Never turn an
        # expression, substitution, redirect or script block into implicit consent.
        if for_allow and re.search(r"[$`<>(){}]", command):
            return False
        segments = [s.strip() for s in re.split(r"[;|&\r\n]+", command) if s.strip()]
        if not segments:
            return False
        if os.name == "nt":
            matches = [fnmatchcase(segment.casefold(), pattern.casefold()) for segment in segments]
        else:
            matches = [fnmatchcase(segment, pattern) for segment in segments]
        return all(matches) if for_allow else any(matches)
    paths = call_paths(name, arguments)
    if paths:
        matches = [_path_matches(path, pattern, for_allow) for path in paths]
        return all(matches) if for_allow else any(matches)
    return fnmatchcase(json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str), pattern)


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


def _folders_of(pattern: str) -> list[str]:
    """The folder a pattern such as private/* or config/** is about, none when it names no folder whole. One
    with brackets in its name (app/[id]/*) gives both ways of reading them."""
    heads = [re.split(signs, pattern.replace("\\", "/"), maxsplit=1)[0] for signs in (r"[*?\[]", r"[*?]")]
    return list(dict.fromkeys(head.rstrip("/").replace("[", "[[]") for head in heads if head.endswith("/") and head.strip("/")))


def command_path_rule(name: str, arguments: dict[str, Any]) -> tuple[str, str, str] | None:
    """A rule about files that a command line runs into: (behavior, rule, the word that matched).

    Rules written for file tools say nothing to a shell, so "never write private/*" used to stop
    write_file and let `Set-Content private/x` through once commands were allowed. A command is
    not parsed as a program: every word of it is tried as a path. A command that names a file or
    folder nobody may read is refused; one that names a file nobody may change is asked about (it
    may only read it), whatever else allows commands."""
    if name not in _COMMAND_TOOLS:
        return None
    context = get_permission_context()
    words = _command_words(str(arguments.get("cmd_command", arguments.get("command", ""))))
    cwd = arguments.get("cwd")
    if cwd not in (None, ""):
        words.append(str(cwd))
    found, names = None, {}  # each word as the paths it may name, worked out once
    for behavior, rules in (("deny", context.deny_rules), ("ask", context.ask_rules)):
        for rule in rules:
            tool, pattern = _split_rule(rule)
            if pattern in (None, "", "*") or not (tool in _READ_TOOLS or tool in _WRITE_TOOLS):
                continue
            wanted = [pattern, *_folders_of(pattern)]
            for word in words:
                if word not in names:
                    near, whole = ([name.rstrip("/") or name for name in kind] for kind in _path_names(word))
                    # "git" and "status" are not files of the project: a rule about its whole path is not about them.
                    names[word] = near, whole if re.search(r"[\\/.~]", word) else []
                if any(_pattern_fits(names[word], text) for text in wanted):
                    if behavior == "deny" and tool in _READ_TOOLS:
                        return "deny", rule, word
                    found = found or ("ask", rule, word)
                    break
    return found


# A host program's own word on a file (Workroom Agent's locks): check(path) gives the reason it is
# closed to the agent, or "". It holds for every tool that opens a file here, whatever the rules allow.
CLOSED = {"check": None}


def closed_reason(path) -> str:
    return str(CLOSED["check"](path) or "") if CLOSED["check"] is not None else ""


def path_is_blocked(path, operation: str = "read") -> bool:
    """Whether a deny or ask rule of the user's covers this file, for a tool that walks a folder
    (grep_search, find_files, list_directory) and must leave such files out of what it reads."""
    if closed_reason(path):
        return True
    context = get_permission_context()
    # Reading: the rules about reading. Changing: those about changing, and about reading as well.
    kinds = _READ_TOOLS if operation == "read" else _WRITE_TOOLS | _READ_TOOLS
    for rule in (*context.deny_rules, *context.ask_rules):
        tool, pattern = _split_rule(rule)
        if pattern not in (None, "", "*") and tool in kinds and _path_matches(path, pattern):
            return True
    return False


def _inside_git_folder(name: str, arguments: dict[str, Any]) -> bool:
    """A call that changes something inside a .git folder. Its config and hooks name programs git
    starts by itself (core.fsmonitor on every status, hooks on a commit), so such a change is never
    let through by acceptEdits alone: it would turn "may edit files" into "may run programs"."""
    for raw in call_paths(name, arguments):
        if any(part.casefold() == ".git" for part in re.split(r"[\\/]+", raw)):
            return True
        if remote_path(raw):
            continue
        try:
            from agent_sim.core.config import get_files_base_path
            root = get_files_base_path().resolve()
            target = Path(raw).expanduser()
            target = target.resolve() if target.is_absolute() else (root / target).resolve()
            # Resolved, so that "sub/../.git", a short 8.3 name or a link into .git are caught too.
            if any(part.casefold() == ".git" for part in target.parts):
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
    for rule in context.deny_rules:
        if rule_matches(rule, name, arguments):
            return PermissionDecision("deny", f"Denied by rule: {rule}. {RULE_STANDS}", explicit=True)
    guarded = command_path_rule(name, arguments)
    if guarded and guarded[0] == "deny":
        return PermissionDecision("deny", f"Denied by rule: {guarded[1]} (the command names {guarded[2]}). {RULE_STANDS}",
                                  explicit=True)
    if read_only is None:
        from agent_sim.core.tool_meta import get_tool_meta
        read_only = get_tool_meta(name).read_only
    # Planning may ask the user (ask_user changes nothing) and keep its own lists.
    if context.mode == "plan" and not read_only and name not in {"enter_plan_mode", "exit_plan_mode", "todo_write", "load_skill",
                                                                 "tool_search", "ask_user"}:
        return PermissionDecision("deny", "Plan mode allows reading and planning only. Approve the saved plan before making changes.", explicit=True)
    for rule in context.ask_rules:
        if rule_matches(rule, name, arguments):
            return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                      f"Confirmation required by rule: {rule}", explicit=True)
    if guarded:
        # Asked even where commands are allowed (a rule, the session, full access): the rule is the user's.
        return PermissionDecision("deny" if context.avoid_permission_prompts else "ask",
                                  f"Confirmation required by rule: {guarded[1]} (the command names {guarded[2]})",
                                  explicit=True)
    for rule in context.allow_rules:
        if rule_matches(rule, name, arguments, for_allow=True):
            return PermissionDecision("allow", f"Allowed by rule: {rule}", explicit=True)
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
