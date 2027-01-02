"""File operations tools (LangChain @tool) with GitHub-style diffs.

In short:
  * a unified diff (--- a/ +++ b/ @@) in the confirmation, the result and dry_run;
  * the file's encoding and line endings are kept (no damage to cp1251/UTF-16/CRLF);
  * atomic writes, an optimistic `expected` check (no lost updates);
  * scan budgets: no tool hangs on node_modules or C:/;
  * tools: file_diff, apply_patch, multi_edit, delete_file among them.
"""
from __future__ import annotations

import difflib
import fnmatch
import hashlib
import inspect
import contextvars
import functools
import os
import re
import stat
import subprocess
import threading
import time
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from langchain_core.tools import tool

from agent_sim.core import agent_trash, folders, get_files_base_path, text_files
from agent_sim.core.confirmation import require_confirmation
from agent_sim.core.write_allow import skip_write_confirmation
from agent_sim.core.permissions import file_access_call, path_is_blocked
from agent_sim.core.debug import ignored as _ignored

# ======================================================================================
# CONSTANTS AND SETTINGS
# ======================================================================================
IGNORE_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".vscode", "node_modules", "bower_components",
    "venv", ".venv", "env", ".env", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", "build", "dist", "out", "target", "_archive",
    ".agent_sim", ".test-deps", ".test-cache", ".next", ".nuxt", ".gradle",
}

IGNORE_EXTENSIONS = {
    '.exe', '.dll', '.so', '.dylib', '.pyc', '.pyo', '.pyd', '.bin', '.obj', '.o', '.a', '.class',
    '.sql', '.sqlite', '.db', '.log',
    '.png', '.jpg', '.jpeg', '.gif', '.ico', '.webp', '.bmp', '.tiff', '.mp3', '.mp4', '.avi', '.mkv',
    '.zip', '.tar', '.gz', '.bz2', '.7z', '.rar', '.pdf', '.docx', '.xlsx', '.pptx',
    '.woff', '.woff2', '.ttf', '.otf', '.wasm',
}

MAX_FILES_TO_SCAN = 10000
FULL_READ_MAX_TOKENS = int(os.environ.get("AGENT_SIM_FULL_READ_MAX_TOKENS", "20000"))


def _read_tokens() -> int:
    """How much one read may hand the model: at most FULL_READ_MAX_TOKENS, and at most a quarter of
    the model's context, so that two reads in one step still leave room on a small local model (its
    results are never shortened afterwards, unlike other tools')."""
    try:
        from agent_sim.core.tool_results import BYTES_PER_TOKEN, context_chars
        context = context_chars() // BYTES_PER_TOKEN
    except Exception:
        return FULL_READ_MAX_TOKENS
    return min(FULL_READ_MAX_TOKENS, max(1000, context // 4))
MAX_FULL_READ_BYTES = 50 * 1024 * 1024
MAX_TEXT_BYTES = 8 * 1024 * 1024          # the ceiling for grep/stats/diff
SCAN_TIME_BUDGET = 5.0                    # seconds for adding up sizes recursively
DIFF_PREVIEW_LINES = 120
DIFF_PREVIEW_CHARS = 4000

_DEFAULTS = {
    "file_max_diff_chars": 12000,
    "file_grep_max_results": 50,
    "file_find_max_results": 100,
    "file_dir_max_entries": 800,
    "file_preserve_encoding": True,
}


def _cfg(name: str):
    default = _DEFAULTS.get(name)
    try:
        from agent_sim.core.config import get_settings
        value = getattr(get_settings(), name, None)
        if value is not None and value != "":
            return value
    except Exception as error:
        _ignored("tools/file_tools.py:79", error)
    env_value = os.environ.get("AGENT_" + name.upper())
    if env_value:
        if isinstance(default, bool):
            return env_value.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(default, int):
            try:
                return int(env_value)
            except ValueError:
                return default
    return default


def _num(name: str) -> float:
    try:
        return float(_cfg(name))
    except (TypeError, ValueError):
        return float(_DEFAULTS[name])


# ======================================================================================
# TOKENS / FORMATTING
# ======================================================================================
_TIKTOKEN_ENCODING = None


def _get_encoding():
    """The tiktoken encoding, loaded on first use (when the library is installed)."""
    global _TIKTOKEN_ENCODING
    if _TIKTOKEN_ENCODING is not None:
        return _TIKTOKEN_ENCODING
    try:
        from agent_sim.core.vocabulary import encoding
        _TIKTOKEN_ENCODING = encoding()
    except Exception:
        _TIKTOKEN_ENCODING = False
    return _TIKTOKEN_ENCODING


def count_tokens(text: str) -> int:
    enc = _get_encoding()
    if not enc:
        return max(1, len(text) // 4)
    try:
        return len(enc.encode(text, disallowed_special=()))
    except Exception:
        return max(1, len(text) // 4)


def _format_size(size_in_bytes: float) -> str:
    size = float(size_in_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024.0:
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}".replace(".0 ", " ")
        size /= 1024.0
    return f"{size:.1f} PB"


def _format_datetime(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception as error:
        _ignored("tools/file_tools.py:141", error)
        return "N/A"


def _resolve(path: str, operation: str = "read") -> Path:
    from agent_sim.core.permissions import resolve_file_path
    return Path(resolve_file_path(path, base=get_files_base_path().resolve(), operation=operation)).resolve()


def _rel(p: Path) -> str:
    try:
        return p.relative_to(get_files_base_path().resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _clip(text: str, max_lines: Optional[int] = None, max_chars: Optional[int] = None) -> str:
    """The beginning of a change, by whole lines, and how many are left out. Only a line that is too long
    by itself (a minified file) is cut inside."""
    if not text:
        return "(no changes)"
    room, lines, kept, cut = max_chars or DIFF_PREVIEW_CHARS, text.splitlines(), [], False
    for line in lines[:max_lines or DIFF_PREVIEW_LINES]:
        if len(line) > room:
            if not any(row.startswith(("+", "-")) and not row.startswith(("+++ ", "--- ")) for row in kept):
                kept.append(line[:room])
                cut = True
            break
        kept.append(line)
        room -= len(line) + 1
    if cut or len(kept) < len(lines):
        kept.append(f"... [preview truncated: {len(lines) - len(kept)} more line(s)] ...")
    return "\n".join(kept)


# ======================================================================================
# A FILE'S TEXT: encoding, BOM, line endings, binary or not
# ======================================================================================
@dataclass
class _TextFile:
    text: str                 # always with '\n'
    encoding: str
    raw: bytes
    is_new: bool = False


def _looks_binary(raw: bytes) -> bool:
    head = raw[:8192]
    if head.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
        return False
    if b"\x00" in head:
        even, odd = head[0::2].count(0), head[1::2].count(0)
        return max(even, odd) < len(head) // 4
    return False


# What each file held when a writing call first read it, for its preview and approval card. The
# write after the approval compares the file with it: a change made while the card was open (the
# user's editor, another chat) is refused rather than overwritten.
_SEEN: "contextvars.ContextVar[Optional[Dict[str, Optional[str]]]]" = contextvars.ContextVar("file_tools_seen", default=None)


def _watch_reads(function):
    """A writing tool's call: what it reads first is remembered until it writes."""
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        token = _SEEN.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _SEEN.reset(token)
    return wrapped


def _seen_digest(raw: Optional[bytes]) -> Optional[str]:
    return hashlib.sha256(raw).hexdigest() if raw is not None else None


def _read_text_file(p: Path) -> _TextFile:
    seen = _SEEN.get()
    if seen is not None and str(p) not in seen:
        seen[str(p)] = _seen_digest(p.read_bytes()) if p.is_file() else None
    if not p.exists():
        return _TextFile(text="", encoding="utf-8", raw=b"", is_new=True)
    raw = p.read_bytes()
    if _looks_binary(raw):
        raise ValueError(f"{p.name} looks like a binary file; refusing to read/edit it as text.")
    encoding = text_files.encoding_of(raw)
    text = text_files.decode(raw, encoding).replace("\r\n", "\n").replace("\r", "\n")
    return _TextFile(text=text, encoding=encoding, raw=raw)


def _persist(p: Path, data: bytes, expected: Optional[bytes] = None, whole: bool = False) -> bool:
    """Every write goes through the file history (a copy before it, for "revert this turn" and
    /rewind).

    whole: the agent wrote all of the file, not some of its lines.
    """
    from agent_sim.core.file_history import write_bytes_with_checkpoint
    seen = _SEEN.get()
    if seen is not None and str(p) in seen and _seen_digest(p.read_bytes() if p.is_file() else None) != seen[str(p)]:
        raise RuntimeError("the file changed on disk while the approval was open (the user or another chat edited it); "
                           "nothing was written: read it again and redo the change")
    written = bool(write_bytes_with_checkpoint(p, data, expected=expected))
    if whole or expected is None:
        _saw(p, data)
    else:
        _edited(p, expected, data)
    if seen is not None:
        seen[str(p)] = _seen_digest(p.read_bytes() if p.is_file() else None)  # a second write of the same call goes on from here
    return written


# ======================================================================================
# DIFF (GitHub style)
# ======================================================================================
def _unified_diff(old: str, new: str, rel: str, context: int = 3,
                  old_label: Optional[str] = None, new_label: Optional[str] = None) -> str:
    return "\n".join(difflib.unified_diff(
        old.splitlines(), new.splitlines(),
        fromfile=old_label or (f"a/{rel}" if old else "/dev/null"),
        tofile=new_label or (f"b/{rel}" if new else "/dev/null"),
        lineterm="", n=context,
    ))


def _diff_stats(diff: str) -> str:
    if not diff:
        return "no changes"
    added = sum(1 for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff.splitlines() if line.startswith("-") and not line.startswith("---"))
    hunks = sum(1 for line in diff.splitlines() if line.startswith("@@"))
    return f"+{added} -{removed} lines, {hunks} hunk(s)"


def _diff_block(diff: str, limit: Optional[int] = None) -> str:
    limit = int(_num("file_max_diff_chars")) if limit is None else limit
    if not diff:
        return "(files are identical)"
    body = diff if len(diff) <= limit else _clip(diff, max_lines=10 ** 6, max_chars=limit)
    return f"```diff\n{body}\n```"


# ======================================================================================
# READ CACHE (compatible with the earlier API)
# ======================================================================================
_READ_CACHE: Dict[tuple, tuple] = {}
_READ_CACHE_LOCK = threading.RLock()
_READ_SCOPE: ContextVar[Optional[str]] = ContextVar("file_read_scope", default=None)

FILE_UNCHANGED_STUB = ("File unchanged since last read. The content from the earlier read_file "
                       "result in this conversation is still current; refer to it. "
                       "Use force=True if that content is no longer in context.")


@contextmanager
def scoped_read_cache(scope: str):
    token = _READ_SCOPE.set(scope)
    try:
        yield
    finally:
        _READ_SCOPE.reset(token)


def clear_read_cache() -> None:
    with _READ_CACHE_LOCK:
        _READ_CACHE.clear()


# ======================================================================================
# WHAT AN AGENT LAST SAW OF A FILE
# ======================================================================================
# write_file replaces a whole file by what the model remembers of it: a change somebody else made since (the
# user's editor, another chat, a subagent) would be gone without a word. Such a write is refused once, with the
# change shown; what the agent writes next it writes knowing it.
_KNOWN: Dict[Tuple[str, str], Tuple[str, Optional[bytes]]] = {}  # (subagent, path) -> (digest, the content when short)
_READING: Dict[Tuple[str, str], Tuple[str, int]] = {}  # a file read anew in pieces -> (digest, read up to this line)
_KNOWN_FILES, _KNOWN_BYTES = 200, 100_000


def _known_key(p: Path) -> Tuple[str, str]:
    from agent_sim.core.subagents import _job_session
    return _job_session.get(), os.path.normcase(str(p))


def _saw(p: Path, raw: bytes) -> None:
    key = _known_key(p)
    with _READ_CACHE_LOCK:
        _KNOWN.pop(key, None)
        _READING.pop(key, None)
        _KNOWN[key] = (_seen_digest(raw), raw if len(raw) <= _KNOWN_BYTES else None)
        while len(_KNOWN) > _KNOWN_FILES:
            _KNOWN.pop(next(iter(_KNOWN)))


def _saw_piece(p: Path, raw: bytes, first: int, following: int, more: bool) -> None:
    """A reading of some lines. The file as it is now is known once all its pieces were read, from the first one."""
    key, digest = _known_key(p), _seen_digest(raw)
    with _READ_CACHE_LOCK:
        known, (of, upto) = _KNOWN.get(key), _READING.get(key, ("", 1))
        if known is not None and known[0] == digest:
            return
        reached = max(following, upto if of == digest else 1) if first <= (upto if of == digest else 1) else None
        if known is None or (reached is not None and not more):
            _saw(p, raw)
        elif reached is not None:
            _READING[key] = (digest, reached)


def _edited(p: Path, before: bytes, after: bytes) -> None:
    """Some lines were put into the file as it is: the rest of it is as known, or as unknown, as it was."""
    known = _KNOWN.get(_known_key(p))
    if known is not None and known[0] == _seen_digest(before):
        _saw(p, after)


def _undone_by(plan: "_Plan") -> Optional[str]:
    """What somebody else changed since the agent last saw the file and this write would undo, as a diff (empty
    when the file as it was is not at hand); None when nothing is lost."""
    known = _KNOWN.get(_known_key(plan.p))
    if plan.expected is None or known is None or known[0] == _seen_digest(plan.expected):
        return None
    _saw(plan.p, plan.expected)
    if known[1] is None:
        return ""
    old = known[1].decode(text_files.encoding_of(known[1]), errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    was, now, new = (Counter(text.splitlines()) for text in (old, plan.old, plan.new))
    if not (now - was) - new and not (was - now) & (new - now):
        return None  # the agent learned of it another way, and keeps it
    return _unified_diff(old, plan.old, _rel(plan.p))


def _refusal_of(path: str, change: str) -> str:
    said = (f"Error: nothing was written: {path} has changed since you last saw all of it (by the user, another "
            "chat, a subagent or a program), and this content would undo that.\n")
    if change:
        return (said + f"What changed since:\n{_diff_block(change)}\nPut your own change in with edit_file, or call "
                "write_file with a content that keeps these lines. Leave them out only if they are to go.")
    return said + "Read it again with read_file, then put your change in with edit_file or write it with what is new kept."


def known_files() -> Dict[str, str]:
    """What the main agent knows of the project's files, for a chat that is opened again later."""
    with _READ_CACHE_LOCK:
        return {path: digest for (agent, path), (digest, _content) in _KNOWN.items() if not agent}


def restore_known_files(rows: Dict[str, str]) -> None:
    with _READ_CACHE_LOCK:
        _KNOWN.update({("", str(path)): (str(digest), None) for path, digest in list(rows.items())[-_KNOWN_FILES:]})


def forget_files(paths=None) -> None:
    """The agent at work changed these itself another way (a command of its own): no news to it. None: all files."""
    with _READ_CACHE_LOCK:
        if paths is None:
            _KNOWN.clear()
            _READING.clear()
        for path in paths or ():
            _KNOWN.pop(_known_key(path), None)


def _number_lines(text: str, start_line: int = 1) -> str:
    return "".join(f"{number:6d}\t{line}"
                   for number, line in enumerate(text.splitlines(keepends=True), start_line))


# ======================================================================================
# CONFIRMATIONS: show the diff, not the whole content
# ======================================================================================
try:
    _skip_params = inspect.signature(skip_write_confirmation).parameters
    _SKIP_ACCEPTS_KWARGS = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in _skip_params.values())
    _SKIP_NAMES = set(_skip_params)
except (TypeError, ValueError):
    _SKIP_ACCEPTS_KWARGS = True
    _SKIP_NAMES = set()


def _skip_write(*args, **kwargs):
    """Pass the allow list only the arguments it understands."""
    if _SKIP_ACCEPTS_KWARGS:
        return skip_write_confirmation(*args, **kwargs)
    return skip_write_confirmation(*args, **{k: v for k, v in kwargs.items() if k in _SKIP_NAMES})


@require_confirmation("tool.writeFile",
                      title="tool.writeFileTitle",
                      deny_result="The user declined writing this file.",
                      skip_if=_skip_write, tool="write_file", whole=("preview",))
def _write_confirmed(path: str, content: str, preview: str = "") -> str:
    return _apply_write(path, content)


@require_confirmation("tool.editFile",
                      title="tool.editFileTitle",
                      deny_result="The user declined this edit.",
                      skip_if=_skip_write, tool="edit_file", whole=("preview",))
def _edit_confirmed(path: str, old_string: str, new_string: str,
                    replace_all: bool = False, preview: str = "") -> str:
    return _apply_edits(path, [{"old_string": old_string, "new_string": new_string,
                                "replace_all": replace_all}])


@require_confirmation("tool.multiEdit",
                      title="tool.multiEditTitle",
                      deny_result="The user declined this edit.",
                      skip_if=_skip_write, tool="multi_edit", whole=("preview",))
def _multi_edit_confirmed(path: str, edits: List[Dict[str, Any]], preview: str = "") -> str:
    return _apply_edits(path, edits)


@require_confirmation("tool.applyPatch",
                      title="tool.applyPatchTitle",
                      deny_result="The user declined applying this patch.",
                      skip_if=_skip_write, tool="apply_patch", whole=("preview",))
def _patch_confirmed(patch: str, preview: str = "", fuzzy: bool = True) -> str:
    return _apply_patch(patch, fuzzy=fuzzy)


@require_confirmation("tool.createDirectory",
                      title="tool.createDirectoryTitle",
                      deny_result="The user declined creating this directory.",
                      skip_if=_skip_write, tool="create_directory")
def _mkdir_confirmed(path: str) -> str:
    p = _resolve(path, operation="write")
    existed = p.is_dir()
    p.mkdir(parents=True, exist_ok=True)
    return (f"Directory already exists: {path}" if existed else f"Created directory: {path}") + \
           f"\nAbsolute path: {p}"


@require_confirmation("tool.delete",
                      title="tool.deleteTitle",
                      deny_result="The user declined deleting this.",
                      skip_if=_skip_write, tool="delete_file")
def _delete_confirmed(path: str, permanent: bool = False, preview: str = "") -> str:
    from agent_sim.core.file_history import removed

    p = _resolve(path, operation="write")
    if not p.exists():
        return f"Error: path not found: {path}"
    folder = p.is_dir()
    if permanent:
        gone = _contents(p)
        if not folders.remove(p):
            raise OSError(f"{path}: a program holds a part of it open, and that part is still there")
        removed(gone, for_good=True)
        return f"Permanently deleted {'directory' if folder else 'file'}: {path}"
    destination, whole = _put_aside(p)
    return (f"Moved {'directory ' if folder else ''}to trash: {path}\nTrash location: {destination}\n(" +
            ("restore it from there if needed)" if not whole else
             f"too much to copy: it stays on this disk for {agent_trash.DAYS} days and can be moved back from there)"))


def _contents(p: Path) -> Optional[Dict[Path, Tuple[bytes, int]]]:
    """What is about to be deleted, {file: (its content, its mode)}, so that undoing the turn brings it back. None of a
    folder of very many files (node_modules and the like) or of a very large one: that is moved whole."""
    found: Dict[Path, Tuple[bytes, int]] = {}
    total = 0
    try:
        for one in [p] if p.is_file() else p.rglob("*"):
            if one.is_file() and not one.is_symlink():
                seen = one.stat()
                total += seen.st_size
                if len(found) >= 300 or total > 20_000_000:
                    return None
                found[one] = one.read_bytes(), stat.S_IMODE(seen.st_mode)
    except OSError:
        return None
    return found


def _put_aside(p: Path) -> Tuple[Path, bool]:
    """Delete p so that it can be had back: (where it lies now, whether it was moved whole, for want of room for a copy)."""
    from agent_sim.core.file_history import put_aside, removed
    from agent_sim.core.permissions import get_permission_context
    from agent_sim.core.tool_results import get_session_dir

    base, session, gone = get_files_base_path().resolve(), get_session_dir().resolve(), _contents(p)
    others = [Path(one).expanduser().resolve() for one in get_permission_context().additional_working_directories]
    root = next((one for one in (base, *others) if p != one and p.is_relative_to(one)), base)
    if gone is not None:
        try:
            destination = agent_trash.place(session, p, root, session)
            folders.carry(p, destination)
            removed(gone)
            return destination, False
        except OSError:  # a path too long for Windows, a full disk: then it stays on its own
            if not p.exists():
                raise
    destination = agent_trash.place(root, p, root, session)
    try:
        folders.carry(p, destination, copy=False)
    except PermissionError as exc:
        raise OSError(f"{_rel(p)} was not deleted: a program holds it, or something in it, open") from exc
    if gone is None:
        put_aside(p, destination)
    else:
        removed(gone)
    return destination, gone is None


# ======================================================================================
# CHANGE PLANS
# ======================================================================================
@dataclass
class _Plan:
    p: Path
    old: str
    new: str
    encoding: str
    data: bytes  # the file's new content: its encoding, its line ends, and the lines that stay as they were
    expected: Optional[bytes]
    is_new: bool = False

    def diff(self, context: int = 3) -> str:
        return _unified_diff(self.old, self.new, _rel(self.p), context)


def _planned(p: Path, current: _TextFile, new: str) -> _Plan:
    """Raises before anybody is asked when the new text does not fit into the file's encoding: it went in as question marks."""
    if current.is_new or not bool(_cfg("file_preserve_encoding")):
        data = new.encode("utf-8")
    else:
        try:
            data = text_files.written(current.raw, new, current.encoding)
        except text_files.NoSuchCharacter as exc:
            raise ValueError(f"nothing was written to {_rel(p)}: {exc}. Say it with characters that encoding has; or, if what "
                             "reads the file can do with UTF-8, convert the file first and repeat the change.") from exc
    return _Plan(p=p, old=current.text, new=new, encoding=current.encoding, data=data,
                 expected=None if current.is_new else current.raw, is_new=current.is_new)


def _plan_write(path: str, content: str) -> _Plan:
    p = _resolve(path, operation="write")
    return _planned(p, _read_text_file(p), content.replace("\r\n", "\n").replace("\r", "\n"))


def _apply_write(path: str, content: str) -> str:
    plan = _plan_write(path, content)
    if not plan.is_new and plan.old == plan.new:
        return f"File unchanged: {path}"
    diff = plan.diff()
    try:
        from agent_sim.ui.console import stream_file_write_preview
        stream_file_write_preview(path, diff or plan.new, written=plan.new)
    except Exception as error:
        _ignored("tools/file_tools.py:458", error)
    changed = _persist(plan.p, plan.data, plan.expected, whole=True)
    if not changed:
        return f"File unchanged: {path}"
    action = "Created" if plan.is_new else "Updated"
    extra = "" if plan.encoding.lower() in ("utf-8", "ascii") else f" | encoding preserved: {plan.encoding}"
    return (f"{action}: {path} [{_diff_stats(diff)}{extra}]\n"
            f"Absolute path: {plan.p}\n"
            f"file:// URL: {plan.p.as_uri()}\n\n{_diff_block(diff)}")


_LINE_END = re.compile(r"[ \t]*(?:\n|\Z)")


def _spans(text: str, piece: str, front: bool, back: bool) -> List[Tuple[int, int]]:
    """Where the piece stands, as (start, end); front and back: only at the beginning of a line, only at the end of one.
    Two of three equal lines stand there twice, one place over the other: which two were meant is not known either."""
    found, at = [], text.find(piece)
    while at >= 0:
        end = at + len(piece)
        if (not front or not at or text[at - 1] == "\n") and (not back or _LINE_END.match(text, end)):
            found.append((at, end))
        at = text.find(piece, at + 1 if piece.strip() else end)
    return found


def _locate(text: str, needle: str) -> Tuple[List[Tuple[int, int]], bool, bool]:
    """Where the text stands, and whether the line breaks in front of it and behind it were let go: models often quote one
    too many. What is left has to fill its lines then, or `a = 1` would be found inside `aa = 10`; and the breaks do not
    choose between two places of it, for they are what was quoted wrong."""
    found = _spans(text, needle, False, False)
    core, front, back = needle.strip("\n"), needle.startswith("\n"), needle.endswith("\n")
    if found or not core or not (front or back):
        return found, False, False
    found = _spans(text, core, front, back)
    if len(found) == 1:
        (start, end), lead = found[0], needle.index(core)
        tail = len(needle) - lead - len(core)
        if text.endswith("\n" * lead, 0, start):  # this side is as quoted, and is changed as asked
            return [(start - lead, end)], False, True
        if text.startswith("\n" * tail, end):
            return [(start, end + tail)], True, False
    return found, front, back


def _not_found(text: str, needle: str) -> str:
    """Why the text was not found: points at the nearest match."""
    normalized_needle = needle.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    normalized_text = text.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    if normalized_needle in normalized_text:
        return ("old_string matches only with different quote styles (curly vs straight). "
                "Fix the quotes and retry.")

    first_line = next((line for line in needle.splitlines() if line.strip()), "")
    if first_line:
        target = first_line.strip()
        for number, line in enumerate(text.splitlines(), 1):
            if line.strip() == target:
                return (f"old_string not found exactly, but its first line matches line {number} "
                        f"(likely different indentation/whitespace). "
                        f"Re-read that region with read_file and copy the text verbatim.")
    return ("old_string not found in file. Ensure exact indentation, spacing and line endings "
            "(the tool normalizes CRLF, so copy the text as shown by read_file).")


def _plan_edits(path: str, edits: List[Dict[str, Any]]) -> Tuple[Optional[_Plan], Optional[str], int]:
    p = _resolve(path, operation="write")
    if not p.is_file():
        return None, f"Error: not a file or not found: {path}", 0
    current = _read_text_file(p)
    text = current.text
    total = 0
    for number, edit in enumerate(edits, 1):
        old = str(edit.get("old_string", "")).replace("\r\n", "\n").replace("\r", "\n")
        new = str(edit.get("new_string", "")).replace("\r\n", "\n").replace("\r", "\n")
        replace_all = bool(edit.get("replace_all", False))
        if not old:
            return None, f"Error in edit #{number}: old_string must not be empty; provide exact text to replace.", 0
        places, front, back = _locate(text, old)
        if not places:
            return None, f"Error in edit #{number}: {_not_found(text, old)}", 0
        if not replace_all and len(places) > 1:
            return None, (f"Error in edit #{number}: old_string is not unique (found {len(places)} times). "
                          "Add surrounding context or set replace_all=True."), 0
        # A break the file has not was nobody's wish to change: those around the place stay, in the new text too.
        new = new.lstrip("\n") if front else new
        new = new.rstrip("\n") if back else new
        pieces, at = [], 0
        for start, end in places:
            if start < at:
                continue
            total += 1
            if (front or back) and not new and "\n" not in (text[start], text[end - 1]) and (not start or text[start - 1] == "\n"):
                line_end = _LINE_END.match(text, end)  # a line taken out whole goes with its break
                end = line_end.end() if line_end else end
            pieces += [text[at:start], new]
            at = end
        text = "".join(pieces) + text[at:]
    return _planned(p, current, text), None, total


def _apply_edits(path: str, edits: List[Dict[str, Any]]) -> str:
    plan, error, total = _plan_edits(path, edits)
    if error:
        return error
    if plan.old == plan.new:
        return f"File unchanged: {path}"
    diff = plan.diff()
    changed = _persist(plan.p, plan.data, plan.expected)
    if not changed:
        return f"File unchanged: {path}"
    return (f"Updated {path}: {total} replacement(s) [{_diff_stats(diff)}]\n"
            f"Absolute path: {plan.p}\n\n{_diff_block(diff)}")


# ======================================================================================
# UNIFIED PATCH: parsing and applying
# ======================================================================================
@dataclass
class _Hunk:
    old_start: int
    old_count: int
    lines: List[str] = field(default_factory=list)


@dataclass
class _FilePatch:
    old_path: str = ""
    new_path: str = ""
    hunks: List[_Hunk] = field(default_factory=list)


def _strip_diff_prefix(value: str) -> str:
    value = value.split("\t")[0].strip()
    if value in ("/dev/null", "null"):
        return ""
    if value.startswith(("a/", "b/")):
        return value[2:]
    return value


def _parse_patch(patch: str) -> List[_FilePatch]:
    lines = patch.replace("\r\n", "\n").split("\n")
    files: List[_FilePatch] = []
    current: Optional[_FilePatch] = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            current = _FilePatch()
            files.append(current)
            i += 1
            continue
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            if current is None or current.hunks:
                current = _FilePatch()
                files.append(current)
            current.old_path = _strip_diff_prefix(line[4:])
            current.new_path = _strip_diff_prefix(lines[i + 1][4:])
            i += 2
            continue
        if line.startswith("@@"):
            match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if not match:
                raise ValueError(f"malformed hunk header: {line}")
            if current is None:
                current = _FilePatch()
                files.append(current)
            hunk = _Hunk(old_start=int(match.group(1)), old_count=int(match.group(2) or 1))
            i += 1
            while i < len(lines):
                body = lines[i]
                if body.startswith(("@@", "--- ", "diff --git ", "+++ ")):
                    break
                if body.startswith("\\"):
                    i += 1
                    continue
                if body[:1] in (" ", "+", "-"):
                    hunk.lines.append(body)
                    i += 1
                    continue
                if body == "" and i < len(lines) - 1:
                    hunk.lines.append(" ")
                    i += 1
                    continue
                break
            # An empty line after the piece ends the patch: it is no line of the file when the header does not count it.
            while hunk.lines[-1:] == [" "] and sum(line[0] != "+" for line in hunk.lines) > hunk.old_count:
                hunk.lines.pop()
            current.hunks.append(hunk)
            continue
        i += 1
    return [f for f in files if f.hunks and (f.old_path or f.new_path)]


def _find_block(lines: List[str], quoted: List[Tuple[str, str]], hint: int, fuzzy: bool) -> Optional[List[Optional[int]]]:
    """For every quoted line, given with its sign, its line of the file: exactly, else but for the blanks at its ends, else
    (fuzzy) nearly all of them, with None for a line the file has not."""
    size = len(quoted)
    if size > len(lines):
        return None
    for key in (str, str.strip):
        block = [key(line) for _sign, line in quoted]
        if [key(line) for line in lines[hint:hint + size]] == block:
            return list(range(hint, hint + size))
        own = [key(line) for line in lines]
        places = [at for at in range(len(own) - size + 1) if own[at] == block[0] and own[at:at + size] == block]
        if places:
            at = min(places, key=lambda place: abs(place - hint))
            return list(range(at, at + size))

    if not fuzzy:
        return None
    window = 60
    start = max(0, hint - window)
    stop = min(len(own) - size, hint + window)
    matcher = difflib.SequenceMatcher(None, block, [], autojunk=False)
    best, best_ratio = 0, 0.0
    for at in range(start, max(start, stop) + 1):
        matcher.set_seq2(own[at:at + size])
        ratio = matcher.ratio()
        if ratio > best_ratio:
            best, best_ratio = at, ratio
    if best_ratio < 0.88:
        return None
    where: List[Optional[int]] = [None] * size
    matcher.set_seq2(own[best:best + size + size // 8 + 1])  # the file may have lines in between that the patch does not know of
    for tag, a, a_end, b, b_end in matcher.get_opcodes():
        if (tag != "equal" or a_end - a == 1) and any(sign == "-" for sign, _line in quoted[a:a_end]):
            return None  # a line to take away is there as quoted, beside another one that is
        if a_end - a == b_end - b:
            where[a:a_end] = range(best + b, best + b_end)
    return where


def _indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def _indented(line: str, indents: Set[Tuple[str, str]]) -> str:
    """An added line with the file's indentation when the patch has another one: the quoted lines tell it, each pair being
    the patch's indentation and the file's."""
    if not line.strip() or all(theirs == own for theirs, own in indents):
        return line
    indent = _indent(line)
    same = {own for theirs, own in indents if theirs == indent}
    if len(same) == 1:
        return same.pop() + line[len(indent):]
    # (what the file has more of, what it has less of), one and the same for all the quoted lines
    shifts = {(own[:len(own) - len(theirs)], "") if own.endswith(theirs) else
              ("", theirs[:len(theirs) - len(own)]) if theirs.endswith(own) else None for theirs, own in indents}
    shift = shifts.pop() if len(shifts) == 1 and not same else None
    if shift is None or not line.startswith(shift[1]):
        raise ValueError("is indented another way than the file, and does not tell how its new lines are indented there.")
    return shift[0] + line[len(shift[1]):]


def _laid(lines: List[str], hunk: _Hunk, offset: int, fuzzy: bool) -> Tuple[int, int, List[str]]:
    """(from, to, what these lines of the file become). Only the lines marked - and + change the file. Those quoted beside
    them stay as the file has them: they are often from memory, and written back they undid what the file said."""
    quoted = [(line[0], line[1:]) for line in hunk.lines if line[0] != "+"]
    added = [line[1:] for line in hunk.lines if line[0] == "+"]
    if not lines and not any(line.strip() for _sign, line in quoted):
        return 0, 0, added
    if not quoted:
        if hunk.old_count:
            raise ValueError("quotes no line of the file, and so does not tell where its lines belong.")
        at = min(hunk.old_start + offset, len(lines))  # such a header names the line the new ones come after
        return at, at, added
    where = _find_block(lines, quoted, max(0, hunk.old_start - 1 + offset), fuzzy)
    if where is None:
        raise ValueError("does not match the file. Expected context:\n" + "\n".join(line for _sign, line in quoted[:6]))
    indents = {(_indent(line), _indent(lines[at])) for (_sign, line), at in zip(quoted, where)
               if at is not None and line.strip() and line.strip() == lines[at].strip()}
    first = at = next(place for place in where if place is not None)
    now: List[str] = []
    waiting: List[str] = []  # added lines that have no place yet
    beside = False           # the line before them in the patch is the file's line before `at`
    places = iter(where)
    for line in hunk.lines:
        if line[0] == "+":
            waiting.append(_indented(line[1:], indents))
            continue
        place = next(places)
        if place is None:
            if beside:
                now, waiting, beside = now + waiting, [], False
            continue
        unknown = lines[at:place]
        if waiting and beside and unknown:
            raise ValueError("adds lines between two that are not neighbours in the file.")
        now += waiting + unknown if beside else unknown + waiting
        now += [lines[place]] if line[0] == " " else []
        waiting, at, beside = [], place + 1, True
    if waiting and not beside:
        raise ValueError("adds lines after one the file has not.")
    return first, at, now + waiting


def _apply_hunks(text: str, hunks: List[_Hunk], fuzzy: bool) -> str:
    trailing_newline = text.endswith("\n")
    lines = text.split("\n") if text else []
    if trailing_newline:
        lines.pop()
    moved: List[Tuple[int, int]] = []  # (the line a piece began at, by how much it moved those after it)
    for number, hunk in enumerate(hunks, 1):
        try:
            first, after, now = _laid(lines, hunk, sum(by for start, by in moved if start <= hunk.old_start), fuzzy)
        except ValueError as exc:
            raise ValueError(f"hunk #{number} (around line {hunk.old_start}) {exc}\n"
                             "Re-read the file and regenerate the patch.") from None
        lines[first:after] = now
        moved.append((hunk.old_start, len(now) - (after - first)))
    result = "\n".join(lines)
    if trailing_newline or not text:
        result += "\n" if result else ""
    return result


def _plan_patch(patch: str, fuzzy: bool) -> Tuple[List[Tuple[_Plan, bool]], List[str]]:
    """-> (plans, the paths to delete)."""
    parsed = _parse_patch(patch)
    if not parsed:
        raise ValueError("no recognizable unified-diff hunks found. Expected '--- a/...', '+++ b/...', '@@ ... @@'.")
    plans: List[Tuple[_Plan, bool]] = []
    deletions: List[str] = []
    for file_patch in parsed:
        target = file_patch.new_path or file_patch.old_path
        if not file_patch.new_path:
            deletions.append(target)
            continue
        p = _resolve(target, operation="write")
        current = _read_text_file(p)
        # A file named twice is changed once, by both: the second write found it changed since it was read.
        before = next((number for number, (plan, _) in enumerate(plans) if plan.p == p), len(plans))
        text = plans[before][0].new if before < len(plans) else current.text
        plans[before:before + 1] = [(_planned(p, current, _apply_hunks(text, file_patch.hunks, fuzzy)), False)]
    return plans, deletions


def _patch_preview(patch: str, fuzzy: bool) -> str:
    plans, deletions = _plan_patch(patch, fuzzy)
    parts = [plan.diff() for plan, _ in plans if plan.old != plan.new]
    for target in deletions:
        parts.append(f"[delete file] {target}")
    return "\n".join(parts) or "(patch produces no changes)"


def _apply_patch(patch: str, fuzzy: bool = True) -> str:
    plans, deletions = _plan_patch(patch, fuzzy)
    reports: List[str] = []
    for plan, _ in plans:
        if plan.old == plan.new:
            reports.append(f"unchanged: {_rel(plan.p)}")
            continue
        diff = plan.diff()
        _persist(plan.p, plan.data, plan.expected)
        reports.append(f"{'created' if plan.is_new else 'patched'}: {_rel(plan.p)} [{_diff_stats(diff)}]")
    for target in deletions:
        p = _resolve(target, operation="write")
        if p.is_file():
            _put_aside(p)
            reports.append(f"deleted (moved to trash): {target}")
    combined = "\n".join(plan.diff() for plan, _ in plans if plan.old != plan.new)
    return "Patch applied:\n" + "\n".join(f"  - {line}" for line in reports) + "\n\n" + _diff_block(combined)


# ======================================================================================
# GIT (for file_diff)
# ======================================================================================
def _git_root(p: Path) -> Optional[Path]:
    for parent in [p.parent, *p.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def _git_show(root: Path, ref: str, rel: str) -> str:
    if ref.startswith("-") or "\n" in ref:
        raise ValueError("invalid git ref")
    spec = f":{rel}" if ref.upper() in ("INDEX", "STAGED", ":0") else f"{ref}:{rel}"
    env = os.environ.copy()
    env.update({"GIT_PAGER": "cat", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    # The repository's own configuration must not start a program here (a file-system monitor, a text
    # conversion): this runs with no approval, and the agent may have written .git/config itself.
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "--no-pager", "show", "--no-textconv", spec], cwd=str(root),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, timeout=20, env=env)
    if result.returncode != 0:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip() or f"git show {spec} failed")
    return result.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


# ======================================================================================
# TOOLS: READING
# ======================================================================================
def _scan_dir_stats(dir_path: Path, deadline: float, counter: List[int]) -> Tuple[int, int, bool]:
    size = files = 0
    truncated = False
    try:
        with os.scandir(dir_path) as iterator:
            for entry in iterator:
                if time.monotonic() > deadline or counter[0] >= MAX_FILES_TO_SCAN:
                    return size, files, True
                if entry.name in IGNORE_DIRS:
                    continue
                try:
                    if entry.is_file(follow_symlinks=False):
                        size += entry.stat(follow_symlinks=False).st_size
                        files += 1
                        counter[0] += 1
                    elif entry.is_dir(follow_symlinks=False):
                        sub_size, sub_files, sub_truncated = _scan_dir_stats(Path(entry.path), deadline, counter)
                        size += sub_size
                        files += sub_files
                        truncated = truncated or sub_truncated
                except OSError:
                    continue
    except OSError:
        pass
    return size, files, truncated


@tool
@file_access_call
def list_directory(path: str = ".", sort_by_size_desc: bool = False,
                   with_sizes: bool = True) -> str:
    """CRITICAL: ALWAYS use this tool FIRST to explore directory contents, sizes or file counts.
    DO NOT use console commands ('ls', 'dir', 'du', 'tree', PowerShell) for these tasks.

    Lists files and folders with exact sizes and file counts. Ignored directories
    (node_modules, .git, venv, ...) are never traversed. The recursive size scan has a time/file
    budget, so even a huge tree returns promptly (marked as partial when truncated).

    Args:
        path: Relative path to directory. Default ".".
        sort_by_size_desc: Sort output from largest to smallest.
        with_sizes: Compute recursive sizes/counts for subdirectories (default True).
            Set False for a fast, flat listing of a huge directory.

    Returns:
        Summary of the directory and the list of items with their sizes.
    """
    try:
        p = _resolve(path)
        if not p.is_dir():
            return f"Not a directory: {path}"
        deadline = time.monotonic() + SCAN_TIME_BUDGET
        counter = [0]
        items: List[Dict[str, Any]] = []
        total_size = total_files = 0
        partial = False
        limit = int(_num("file_dir_max_entries"))

        for entry in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if len(items) >= limit:
                partial = True
                break
            if entry.is_symlink():
                items.append({"kind": "link", "name": entry.name, "size": 0, "count": 0, "note": " (symlink, not traversed)"})
                continue
            if entry.is_file():
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                total_size += size
                total_files += 1
                items.append({"kind": "file", "name": entry.name, "size": size, "count": 1, "note": ""})
            elif entry.is_dir():
                if entry.name in IGNORE_DIRS:
                    items.append({"kind": "dir", "name": entry.name + "/", "size": 0, "count": 0, "note": " (ignored)"})
                    continue
                if with_sizes:
                    size, count, truncated = _scan_dir_stats(entry, deadline, counter)
                    partial = partial or truncated
                    note = " (size scan partial)" if truncated else ""
                else:
                    size, count, note = 0, 0, " (sizes skipped)"
                total_size += size
                total_files += count
                items.append({"kind": "dir", "name": entry.name + "/", "size": size, "count": count, "note": note})

        if sort_by_size_desc:
            items.sort(key=lambda item: item["size"], reverse=True)

        lines = []
        for item in items:
            if item["kind"] in ("file", "link"):
                lines.append(f"  [{item['kind'].upper()}] {item['name']} ({_format_size(item['size'])}{item['note']})")
            elif item["note"] and "ignored" in item["note"]:
                lines.append(f"  [DIR] {item['name']}{item['note']}")
            else:
                lines.append(f"  [DIR] {item['name']} ({_format_size(item['size'])}, {item['count']} files){item['note']}")

        header = (f"Directory listing for: {path}\n"
                  f"Total files: {total_files} (excluding ignored)\n"
                  f"Total size: {_format_size(total_size)}{'+' if partial else ''} (excluding ignored)\n"
                  + ("-" * 40))
        if partial:
            header += "\n[note: scan budget reached; use with_sizes=False or a narrower path for exact numbers]"
        return header + "\n" + ("\n".join(lines) if lines else "  (empty)")
    except PermissionError as exc:
        return f"Permission error: {exc}"
    except Exception as exc:
        return f"Error: {exc}"


def _count_lines(p: Path, encoding: str) -> int:
    total = 0
    with open(p, "r", encoding=encoding, errors="replace") as source:
        for _ in source:
            total += 1
    return total


def _read_chunk(p: Path, start_line: int, max_lines: int, max_chars: int,
                start_column: int, encoding: str) -> Dict[str, Any]:
    content: List[str] = []
    char_count = lines_read = 0
    has_more = False
    next_column = 1
    with open(p, "r", encoding=encoding, errors="replace") as source:
        for _ in range(start_line - 1):
            if not source.readline():
                break
        if start_column > 1:
            skipped = source.readline(start_column - 1)
            if skipped.endswith("\n") or len(skipped) < start_column - 1:
                return {"content": "", "lines_read": 0, "char_count": 0, "has_more": False,
                        "next_start_line": start_line, "next_start_column": 1}
        current_column = start_column
        while lines_read < max_lines and char_count < max_chars:
            remaining = max_chars - char_count
            line = source.readline(remaining + 1)
            if not line:
                break
            if len(line) > remaining:
                content.append(line[:remaining])
                char_count += remaining
                next_column = current_column + remaining
                has_more = True
                break
            content.append(line)
            char_count += len(line)
            lines_read += 1
            current_column = 1
        if not has_more:
            has_more = bool(source.read(1))
    return {"content": "".join(content), "lines_read": lines_read, "char_count": char_count,
            "has_more": has_more, "next_start_line": start_line + lines_read,
            "next_start_column": next_column}


def _read_budgeted_chunk(p: Path, start_line: int, max_lines: int, max_chars: int,
                         start_column: int, encoding: str) -> Dict[str, Any]:
    chunk = _read_chunk(p, start_line, min(max_lines, 2000), max_chars, start_column, encoding)
    budget = _read_tokens()
    while True:
        tokens = count_tokens(_number_lines(chunk["content"], start_line))
        if tokens <= budget:
            return chunk
        observed = min(max_chars, max(1, chunk["char_count"]))
        if observed <= 1:
            raise ValueError("FULL_READ_MAX_TOKENS is too small for one numbered character.")
        max_chars = max(1, min(observed - 1, int(observed * budget / tokens * 0.9)))
        chunk = _read_chunk(p, start_line, min(max_lines, 2000), max_chars, start_column, encoding)


@tool
@file_access_call
def read_file(path: str, start_line: int = 1, max_lines: int = 2000, max_chars: int = 2000,
              full: bool = False, force: bool = False, start_column: int = 1,
              line_numbers: bool = True) -> str:
    """Read a text file safely, respecting line and character limits.

    Modes:
      1) DEFAULT (full=False): up to max_lines / max_chars from start_line; continue with the hint.
      2) FULL (full=True): the whole file if it fits FULL_READ_MAX_TOKENS, otherwise the first
         chunk plus continuation instructions.
    start_line may be NEGATIVE to read from the end (e.g. -50 = last 50 lines) - handy for logs.
    Encoding (UTF-8/BOM/UTF-16/cp1251) and line endings are detected automatically; binary files
    are refused instead of being mangled.

    Args:
        path: Relative path to the file.
        start_line: 1-based line to start from; negative counts from the end.
        max_lines: Maximum lines per chunk (capped at 2000).
        max_chars: Hard character limit per chunk.
        full: Attempt a token-guarded whole-file read.
        force: Return content even if this identical read was already returned unchanged.
        start_column: 1-based character column within start_line (for very long lines).
        line_numbers: Prefix lines with numbers (default True). Set False when you need the raw
            text to copy verbatim into edit_file(old_string=...).

    Returns:
        File contents (optionally numbered), or error / chunking instructions.
    """
    try:
        p = _resolve(path)
        if not p.is_file():
            return f"Not a file or not found: {path}"
        if max_lines < 1 or max_chars < 1 or start_column < 1:
            return "Error: max_lines, max_chars and start_column must be positive."
        max_lines = min(max_lines, 2000)
        max_chars = min(max_chars, _read_tokens() * 4)

        stat = p.stat()
        if stat.st_size == 0:
            return f"[Empty file] {path} exists but contains no text."
        if stat.st_size > MAX_FULL_READ_BYTES:
            return (f"Error: file too large ({_format_size(stat.st_size)}); "
                    f"max is {_format_size(MAX_FULL_READ_BYTES)}. Use grep_search to locate the region.")
        raw = p.read_bytes()
        if _looks_binary(raw):
            return f"Error: {path} looks like a binary file ({_format_size(stat.st_size)}); not readable as text."
        encoding = text_files.encoding_of(raw)

        if start_line < 0:
            start_line = max(1, _count_lines(p, encoding) + start_line + 1)
        if start_line < 1:
            return "Error: start_line must not be zero."

        cache_key = (_READ_SCOPE.get(), str(p), start_line, start_column, max_lines, max_chars,
                     full, line_numbers, _read_tokens())
        signature = (stat.st_mtime_ns, stat.st_size)
        with _READ_CACHE_LOCK:
            if not force and _READ_CACHE.get(cache_key) == signature:
                return FILE_UNCHANGED_STUB

        def remembered(result: str) -> str:
            with _READ_CACHE_LOCK:
                if len(_READ_CACHE) >= 1024:
                    _READ_CACHE.pop(next(iter(_READ_CACHE)))
                _READ_CACHE[cache_key] = signature
            return result

        def render(text: str, first_line: int) -> str:
            return _number_lines(text, first_line) if line_numbers else text

        encoding_note = "" if encoding == "utf-8" else f" | encoding: {encoding}"

        if full:
            text = _read_text_file(p).text
            total_lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
            numbered = render(text, 1)
            tokens = count_tokens(numbered)
            header = (f"[Full file read: {total_lines} lines, {_format_size(stat.st_size)}, "
                      f"~{tokens} tokens{encoding_note}]\n")
            if count_tokens(header + numbered) <= _read_tokens():
                _saw(p, raw)
                return remembered(header + numbered)
            chunk = _read_budgeted_chunk(p, start_line, max_lines, max_chars, start_column, encoding)
            _saw_piece(p, raw, start_line, chunk["next_start_line"], True)
            continuation = f"start_line={chunk['next_start_line']}, start_column={chunk['next_start_column']}"
            return remembered(
                f"[PARTIAL READ] File has ~{tokens} tokens (full-read limit {_read_tokens()}). "
                f"Reading in chunks.\nTotal lines: {total_lines}, size: {_format_size(stat.st_size)}"
                f"{encoding_note}\n\n" + render(chunk["content"], start_line)
                + f"\n\n...[To continue, call read_file with {continuation}]...")

        chunk = _read_budgeted_chunk(p, start_line, max_lines, max_chars, start_column, encoding)
        _saw_piece(p, raw, start_line, chunk["next_start_line"], chunk["has_more"])
        if chunk["has_more"]:
            continuation = f"start_line={chunk['next_start_line']}, start_column={chunk['next_start_column']}"
            return remembered(
                render(chunk["content"], start_line)
                + f"\n\n...[File truncated. Lines: {chunk['lines_read']}, chars: {chunk['char_count']}"
                + f"{encoding_note}. Continue with {continuation}, or try full=True]...")
        if not chunk["content"]:
            return f"[End of file] No lines at or after start_line={start_line}."
        return remembered(render(chunk["content"], start_line) + (f"\n[{encoding}]" if encoding_note else ""))
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


@tool
@file_access_call
def get_file_stats(path: str) -> str:
    """Get detailed statistics: size, lines, chars, tokens, encoding, EOL, dates, sha256.
    ALWAYS use this instead of shell commands like 'stat' / 'Get-Item'.

    Args:
        path: Relative path to a file (or directory for a recursive summary).

    Returns:
        Formatted statistics report.
    """
    try:
        p = _resolve(path)
        if not p.exists():
            return f"Error: Path not found: {path}"
        st = os.stat(p, follow_symlinks=False)

        if p.is_dir():
            deadline = time.monotonic() + SCAN_TIME_BUDGET
            counter = [0]
            size, files, truncated = _scan_dir_stats(p, deadline, counter)
            return (f"=== Directory stats: {path} ===\n"
                    f"Files (recursive):   {files}{'+' if truncated else ''}\n"
                    f"Total size:          {_format_size(size)}{'+' if truncated else ''}\n"
                    f"Created:             {_format_datetime(st.st_ctime)}\n"
                    f"Modified:            {_format_datetime(st.st_mtime)}"
                    + ("\n[note: scan budget reached]" if truncated else ""))

        size_bytes = st.st_size
        report = [f"=== File stats: {path} ===",
                  f"Absolute path:         {p}",
                  f"Type:                  file ({p.suffix.lower() or 'no extension'})",
                  f"Size (bytes):          {size_bytes} ({_format_size(size_bytes)})"]
        if p.suffix.lower() in IGNORE_EXTENSIONS:
            report.append("Content stats:         skipped (binary/ignored type)")
        elif size_bytes > MAX_TEXT_BYTES:
            report.append(f"Content stats:         skipped (> {_format_size(MAX_TEXT_BYTES)})")
        else:
            try:
                raw = p.read_bytes()
                if _looks_binary(raw):
                    report.append("Content stats:         skipped (binary content)")
                else:
                    encoding = text_files.encoding_of(raw)
                    text = raw.decode(encoding, errors="replace")
                    newline = "CRLF" if "\r\n" in text else "LF"
                    lines = text.splitlines()
                    report += [f"Encoding:              {encoding}",
                               f"Line endings:          {newline}",
                               f"Lines (total):         {len(lines)}",
                               f"Non-empty lines:       {sum(1 for line in lines if line.strip())}",
                               f"Characters:            {len(text)}",
                               f"Tokens (~estimate):    {count_tokens(text)}",
                               f"SHA256:                {hashlib.sha256(raw).hexdigest()}"]
            except Exception as exc:
                report.append(f"Content stats:         error ({type(exc).__name__})")
        report += [f"Created:               {_format_datetime(st.st_ctime)}",
                   f"Modified (content):    {_format_datetime(st.st_mtime)}",
                   f"Last access:           {_format_datetime(st.st_atime)}"]
        return "\n".join(report)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


# ======================================================================================
# TOOLS: WRITING / EDITING
# ======================================================================================
@tool
@file_access_call
@_watch_reads
def write_file(path: str, content: str, dry_run: bool = False) -> str:
    """Create or overwrite a text file inside the project sandbox.

    The confirmation dialog and the result show a GitHub-style unified diff, not the whole file.
    Encoding and line endings of an existing file are preserved. Prefer edit_file for modifying
    existing files - it is safer and produces a minimal diff.

    Args:
        path: Relative path for the file.
        content: Full new text content.
        dry_run: Only show the diff, write nothing (no confirmation needed).

    Returns:
        Diff report with absolute path and file:// URL, or an error.
    """
    try:
        from agent_sim.core.permissions import closed_add
        added = closed_add(content)
        if added is not None:
            return added
        plan = _plan_write(path, content)
        diff = plan.diff()
        if dry_run:
            if not plan.is_new and plan.old == plan.new:
                return f"[dry-run] File unchanged: {path}"
            return (f"[dry-run] {'Would create' if plan.is_new else 'Would update'} {path} "
                    f"[{_diff_stats(diff)}]\n\n{_diff_block(diff)}")
        if not plan.is_new and plan.old == plan.new:
            return f"File unchanged: {path}"
        change = _undone_by(plan)
        if change is not None:
            return _refusal_of(path, change)
        preview = _clip(diff or f"(new file, {len(plan.new)} chars)")
        return _write_confirmed(path=path, content=content, preview=preview)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


@tool
@file_access_call
@_watch_reads
def edit_file(path: str, old_string: str, new_string: str, replace_all: bool = False,
              dry_run: bool = False) -> str:
    """Exact string replacement (Search & Replace) with a unified-diff result.
    ALWAYS prefer this over write_file for modifying existing files.

    Line endings are normalized before matching, so CRLF files work. If the text is not found,
    the error tells you the line where its first line matches (usually an indentation problem).

    Args:
        path: Relative path to the file.
        old_string: Exact text to replace (copy it verbatim from read_file with line_numbers=False).
        new_string: Replacement text.
        replace_all: Replace every occurrence instead of requiring a unique match.
        dry_run: Only show the resulting diff, write nothing.

    Returns:
        Diff report, or a specific error explaining why the match failed.
    """
    try:
        plan, error, total = _plan_edits(path, [{"old_string": old_string, "new_string": new_string,
                                                 "replace_all": replace_all}])
        if error:
            return error
        diff = plan.diff()
        if dry_run:
            return (f"[dry-run] {path}: {total} replacement(s) [{_diff_stats(diff)}]\n\n{_diff_block(diff)}")
        if plan.old == plan.new:
            return f"File unchanged: {path}"
        return _edit_confirmed(path=path, old_string=old_string, new_string=new_string,
                               replace_all=replace_all, preview=_clip(diff))
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


@tool
@file_access_call
@_watch_reads
def multi_edit(path: str, edits: List[Dict[str, Any]], dry_run: bool = False) -> str:
    """Apply several exact replacements to ONE file atomically and show a single combined diff.

    Edits are applied sequentially; if any of them fails, nothing is written.

    Args:
        path: Relative path to the file.
        edits: List of objects: {"old_string": str, "new_string": str, "replace_all": bool(optional)}.
        dry_run: Only show the combined diff, write nothing.

    Returns:
        Combined diff report, or the error of the first failing edit.
    """
    try:
        if not isinstance(edits, list) or not edits:
            return "Error: edits must be a non-empty list of {old_string, new_string} objects."
        for number, edit in enumerate(edits, 1):
            if not isinstance(edit, dict) or "old_string" not in edit or "new_string" not in edit:
                return f"Error: edit #{number} must contain old_string and new_string."
        plan, error, total = _plan_edits(path, edits)
        if error:
            return error
        diff = plan.diff()
        if dry_run:
            return f"[dry-run] {path}: {total} replacement(s) [{_diff_stats(diff)}]\n\n{_diff_block(diff)}"
        if plan.old == plan.new:
            return f"File unchanged: {path}"
        return _multi_edit_confirmed(path=path, edits=edits, preview=_clip(diff))
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


@tool
@_watch_reads
def apply_patch(patch: str, dry_run: bool = False, fuzzy: bool = True) -> str:
    """Apply a unified-diff patch (git style) to one or more files, atomically per file.

    Accepts standard patches:
        --- a/src/app.py
        +++ b/src/app.py
        @@ -10,7 +10,7 @@
         context line
        -old line
        +new line
    Also handles `diff --git` headers, new files (--- /dev/null) and deletions (+++ /dev/null).
    Deleted files are moved to .agent_sim/trash instead of being destroyed.
    Context is located exactly first, then whitespace-insensitively, then fuzzily (fuzzy=True).

    Args:
        patch: The unified diff text.
        dry_run: Validate and show the resulting diff without writing anything.
        fuzzy: Allow approximate context matching when line numbers drifted.

    Returns:
        Per-file report plus the combined diff, or a precise hunk failure message.
    """
    try:
        if not isinstance(patch, str) or not patch.strip():
            return "Error: patch must not be empty."
        if "GIT binary patch" in patch:
            return "Error: binary git patches are not supported."
        preview = _patch_preview(patch, fuzzy)
        if dry_run:
            return f"[dry-run] Patch is applicable:\n\n{_diff_block(preview)}"
        return _patch_confirmed(patch=patch, preview=_clip(preview), fuzzy=fuzzy)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


@tool
@file_access_call
def create_directory(path: str) -> str:
    """Create a directory (and parents) inside the project sandbox.

    Args:
        path: Relative path for the new directory.

    Returns:
        Success message with the absolute path, or an error.
    """
    try:
        p = _resolve(path, operation="write")
        if p.is_dir():
            return f"Directory already exists: {path}\nAbsolute path: {p}"
        return _mkdir_confirmed(path=path)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


@tool
@file_access_call
def delete_file(path: str, permanent: bool = False) -> str:
    """Delete a file (or directory) inside the project sandbox.

    By default the entry is MOVED to .agent_sim/trash/<timestamp>/ so it can be restored.
    Use permanent=True only when the human explicitly asked for irreversible deletion.

    Args:
        path: Relative path to the file or directory.
        permanent: Delete for real instead of moving to trash.

    Returns:
        Result message with the trash location, or an error.
    """
    try:
        p = _resolve(path, operation="write")
        if not p.exists():
            return f"Error: path not found: {path}"
        size = p.stat().st_size if p.is_file() else _scan_dir_stats(
            p, time.monotonic() + SCAN_TIME_BUDGET, [0])[0]
        preview = (f"{'FILE' if p.is_file() else 'DIRECTORY'} {_format_size(size)}"
                   f"{' — PERMANENT deletion!' if permanent else ' — will be moved to trash'}")
        return _delete_confirmed(path=path, permanent=permanent, preview=preview)
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {exc}"


# ======================================================================================
# TOOL: COMPARING (GitHub-style)
# ======================================================================================
@tool
@file_access_call
def file_diff(path: str, other_path: Optional[str] = None, git_ref: Optional[str] = None,
              context_lines: int = 3, unified: bool = True) -> str:
    """Compare files and show a GitHub-style diff. Read-only, no confirmation needed.

    Three modes:
      * file_diff("a.py", other_path="b.py")     - two files on disk
      * file_diff("a.py", git_ref="HEAD")        - working copy vs a git commit/branch/tag
      * file_diff("a.py", git_ref="INDEX")       - working copy vs the staged version
      * file_diff("a.py")                        - defaults to git_ref="HEAD"

    Args:
        path: Relative path to the file (the "a" side).
        other_path: Optional second file to compare against (the "b" side).
        git_ref: Git revision to compare against (HEAD, HEAD~1, branch, commit sha, INDEX).
        context_lines: Context lines around each change (default 3).
        unified: True for a unified diff; False for a short summary only.

    Returns:
        ```diff fenced unified diff with +/- stats, or a message that files are identical.
    """
    try:
        p = _resolve(path)
        if not p.is_file():
            return f"Error: not a file or not found: {path}"
        left = _read_text_file(p)
        context_lines = max(0, min(int(context_lines), 20))

        if other_path:
            other = _resolve(other_path)
            if not other.is_file():
                return f"Error: not a file or not found: {other_path}"
            right = _read_text_file(other)
            diff = _unified_diff(left.text, right.text, _rel(p), context_lines,
                                 old_label=f"a/{_rel(p)}", new_label=f"b/{_rel(other)}")
            title = f"{_rel(p)}  <->  {_rel(other)}"
        else:
            ref = git_ref or "HEAD"
            root = _git_root(p)
            if root is None:
                return "Error: not inside a git repository; pass other_path to compare two files."
            rel = p.relative_to(root).as_posix()
            try:
                base = _git_show(root, ref, rel)
            except ValueError as exc:
                return f"Error: {exc}"
            diff = _unified_diff(base, left.text, _rel(p), context_lines,
                                 old_label=f"{ref}:{rel}", new_label=f"working:{_rel(p)}")
            title = f"{ref}:{rel}  ->  working copy"

        if not diff:
            return f"No differences: {title}"
        header = f"=== diff: {title} === [{_diff_stats(diff)}]"
        return header + "\n" + (_diff_block(diff) if unified else "(unified=False: summary only)")
    except PermissionError as exc:
        return str(exc)
    except Exception as exc:
        return f"Error: {type(exc).__name__}: {exc}"


# ======================================================================================
# TOOLS: SEARCHING
# ======================================================================================
_FILE_TYPES = {
    "py": {".py", ".pyi", ".pyw"}, "python": {".py", ".pyi", ".pyw"},
    "js": {".js", ".jsx", ".mjs", ".cjs"}, "ts": {".ts", ".tsx", ".mts", ".cts"},
    "rust": {".rs"}, "rs": {".rs"}, "go": {".go"}, "java": {".java"},
    "c": {".c", ".h"}, "cpp": {".cpp", ".cc", ".cxx", ".h", ".hpp"}, "cs": {".cs"},
    "json": {".json", ".jsonl"}, "yaml": {".yaml", ".yml"}, "md": {".md", ".markdown"},
    "html": {".html", ".htm"}, "css": {".css", ".scss", ".sass"},
    "sh": {".sh", ".bash", ".zsh"}, "ps": {".ps1", ".psm1", ".psd1"},
    "xml": {".xml", ".svg"}, "toml": {".toml"}, "txt": {".txt"},
}


def _matches_glob(relative: str, pattern: str) -> bool:
    pattern = pattern.replace("\\", "/")
    name = Path(relative).name
    return (fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(name, pattern)
            or (pattern.startswith("**/") and fnmatch.fnmatch(relative, pattern[3:])))


@tool
@file_access_call
def grep_search(path: str, query: str, file_pattern: str = "*", is_regex: bool = False,
                context_lines: int = 1, output_mode: str = "files_with_matches",
                file_type: Optional[str] = None, multiline: bool = False,
                case_sensitive: bool = False, max_results: int = 50) -> str:
    """Search project text with this tool, never with shell grep/findstr/Select-String.

    Ignored directories and binary types are skipped; large files are streamed line by line
    (multiline mode reads whole files but skips ones over the size cap).

    Args:
        path: Project-relative directory or a single file.
        query: Search text, or a regular expression when is_regex=True.
        file_pattern: Filename or relative-path glob, e.g. "*.py" or "**/*.tsx".
        is_regex: Treat query as a regular expression.
        context_lines: Context lines around matches in content mode (0..100).
        output_mode: files_with_matches (default), content, or count.
        file_type: Language filter: py, js, ts, rust, go, java, ...
        multiline: Allow regex to span line breaks (DOTALL).
        case_sensitive: Match case exactly (default False = case-insensitive).
        max_results: Result cap (max 500).

    Returns:
        Matching files, numbered content blocks, or per-file counts.
    """
    try:
        if output_mode not in {"content", "files_with_matches", "count"}:
            return "Error: output_mode must be content, files_with_matches, or count."
        if not 0 <= context_lines <= 100:
            return "Error: context_lines must be between 0 and 100."
        max_results = max(1, min(int(max_results), 500))
        extensions = None
        if file_type:
            extensions = _FILE_TYPES.get(file_type.lower().lstrip("."))
            if extensions is None:
                return "Error: unknown file_type. Supported: " + ", ".join(sorted(_FILE_TYPES))

        target = _resolve(path)
        if not target.exists():
            return f"Error: Path not found: {path}"
        flags = (0 if case_sensitive else re.IGNORECASE) | (re.DOTALL | re.MULTILINE if multiline else 0)
        pattern = re.compile(query if is_regex else re.escape(query), flags)

        scanned = 0
        skipped_large = 0
        blocked = 0  # files the user's deny or ask rules keep from being read
        if target.is_file():
            candidates = [(target, target.name)]
        else:
            def walk():
                nonlocal scanned
                for root, dirs, files in os.walk(target):
                    dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS
                                     and not (Path(root) / d).is_symlink())
                    for filename in sorted(files):
                        scanned += 1
                        if scanned > MAX_FILES_TO_SCAN:
                            return
                        candidate = Path(root) / filename
                        yield candidate, candidate.relative_to(target).as_posix()
            candidates = walk()

        results: List[str] = []
        matched_files = content_matches = 0
        capped = False
        deadline = time.monotonic() + 30.0

        for file_path, relative in candidates:
            if time.monotonic() > deadline:
                capped = True
                break
            if file_path.suffix.lower() in IGNORE_EXTENSIONS or not _matches_glob(relative, file_pattern):
                continue
            if extensions and file_path.suffix.lower() not in extensions:
                continue
            if path_is_blocked(file_path):
                blocked += 1
                continue
            try:
                if file_path.is_symlink():
                    file_path = _resolve(str(file_path))
                    if path_is_blocked(file_path):
                        blocked += 1
                        continue
                size = file_path.stat().st_size
                if size > MAX_TEXT_BYTES:
                    skipped_large += 1
                    continue
                if multiline:
                    text = file_path.read_text(encoding="utf-8", errors="replace")
                    if "\x00" in text or not pattern.search(text):
                        continue
                    lines = text.splitlines()
                else:
                    with open(file_path, "r", encoding="utf-8", errors="replace") as source:
                        lines = source.readlines()
                    if any("\x00" in line for line in lines[:200]):
                        continue
                    if not any(pattern.search(line) for line in lines):
                        continue
            except (OSError, PermissionError, UnicodeError):
                continue

            matched_files += 1
            if output_mode == "files_with_matches":
                results.append(relative)
            elif output_mode == "count":
                if multiline:
                    hits = sum(1 for _ in pattern.finditer("\n".join(lines)))
                else:
                    hits = sum(1 for line in lines if pattern.search(line))
                results.append(f"{relative}:{hits}")
            else:
                spans: List[Tuple[int, int]] = []
                if multiline:
                    text = "\n".join(lines)
                    for match in pattern.finditer(text):
                        first = text.count("\n", 0, match.start())
                        last = text.count("\n", 0, max(match.start(), match.end() - 1))
                        spans.append((first, last))
                        if len(spans) >= max_results - content_matches:
                            break
                else:
                    for index, line in enumerate(lines):
                        if pattern.search(line):
                            spans.append((index, index))
                            if len(spans) >= max_results - content_matches:
                                break
                for first, last in spans:
                    start = max(0, first - context_lines)
                    selected = lines[start:min(len(lines), last + context_lines + 1)]
                    results.append("\n".join(f"{relative}:{start + offset + 1}: {line.rstrip()}"
                                             for offset, line in enumerate(selected)))
                content_matches += len(spans)

            if (output_mode == "content" and content_matches >= max_results) or matched_files >= max_results:
                capped = True
                break

        if not results:
            return f"No matches found for {query!r} in {path!r}."
        label = (f"Found {content_matches} matching line(s) in {matched_files} file(s)"
                 if output_mode == "content" else f"Found {matched_files} matching file(s)")
        notes = []
        if capped:
            notes.append("result limit reached")
        if skipped_large:
            notes.append(f"{skipped_large} oversized file(s) skipped")
        if blocked:
            notes.append(f"{blocked} file(s) left out by the user's permission rules")
        if scanned > MAX_FILES_TO_SCAN:
            notes.append("scan limit reached")
        return label + (f" ({'; '.join(notes)})" if notes else "") + ":\n" + "\n".join(results)
    except re.error as exc:
        return f"Error: invalid regular expression: {exc}"
    except Exception as exc:
        return f"Error executing search: {exc}"


@tool
@file_access_call
def find_files(path: str, pattern: str, max_results: int = 100) -> str:
    """ALWAYS use this tool to find files by name or extension.
    DO NOT use terminal commands like 'find', 'dir' or 'Get-ChildItem'.

    Matching is a real glob: '*.py' matches Python files only (no substring surprises).
    Patterns may target relative paths too: 'src/**/test_*.py'. If nothing matches the glob,
    a substring fallback is offered and clearly labelled.

    Args:
        path: Relative DIRECTORY to start from (e.g. "." or "src") - not a filename.
        pattern: Glob for file names or relative paths, e.g. "*.ts", "test_*.py", "**/*.json".
        max_results: Result cap (max 1000).

    Returns:
        List of relative file paths matching the pattern.
    """
    try:
        base_dir = _resolve(path)
        if not base_dir.is_dir():
            return (f"Error: Directory not found: {path}\n"
                    f'Hint: path must be a folder (usually "."), pattern is the filename glob '
                    f'(e.g. find_files(path=".", pattern="app.py")).')
        max_results = max(1, min(int(max_results), 1000))
        normalized = pattern.replace("\\", "/")
        matches: List[str] = []
        fallback: List[str] = []
        scanned = blocked = 0
        deadline = time.monotonic() + 15.0
        needle = normalized.strip("*").lower()

        for root, dirs, files in os.walk(base_dir):
            dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS
                             and not (Path(root) / d).is_symlink())
            for filename in sorted(files):
                scanned += 1
                if scanned > MAX_FILES_TO_SCAN or time.monotonic() > deadline:
                    break
                file_path = Path(root) / filename
                relative = file_path.relative_to(base_dir).as_posix()
                exact = _matches_glob(relative, normalized)
                if not exact and not (needle and needle in filename.lower() and len(fallback) < max_results):
                    continue
                if path_is_blocked(file_path):
                    blocked += 1
                elif exact:
                    matches.append(relative)
                    if len(matches) >= max_results:
                        break
                else:
                    fallback.append(relative)
            if len(matches) >= max_results or scanned > MAX_FILES_TO_SCAN:
                break

        left_out = f"\n({blocked} file(s) left out by the user's permission rules)" if blocked else ""
        if matches:
            note = f" (showing first {max_results})" if len(matches) >= max_results else ""
            return f"Found {len(matches)} file(s) matching '{pattern}'{note}:\n" + "\n".join(matches) + left_out
        if fallback:
            return (f"No exact glob matches for '{pattern}'. Substring matches "
                    f"({len(fallback)}):\n" + "\n".join(fallback) + left_out)
        return f"No files found matching '{pattern}' in {path}{left_out}"
    except Exception as exc:
        return f"Error finding files: {exc}"


__all__ = [
    "list_directory", "read_file", "write_file", "create_directory", "edit_file",
    "multi_edit", "apply_patch", "file_diff", "delete_file",
    "grep_search", "find_files", "get_file_stats",
    "count_tokens", "clear_read_cache", "scoped_read_cache", "FILE_UNCHANGED_STUB",
    "IGNORE_DIRS", "IGNORE_EXTENSIONS", "MAX_FILES_TO_SCAN",
    "FULL_READ_MAX_TOKENS", "MAX_FULL_READ_BYTES",
]