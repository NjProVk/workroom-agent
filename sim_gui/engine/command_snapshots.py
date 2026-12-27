"""Copies of the files a console command changes, so "revert this turn" puts them back too
(Settings -> Agent; on by default where git is installed).

The engine keeps a copy before each write of its file tools, but a command (a formatter, a
code generator, git checkout) changes files it never sees. Before run_command the app records
the project's files in a hidden git repository of the chat's own (in its engine folder: the
project's own .git is never touched, and the project needs no git of its own); after the command,
the files that changed are compared with that record and their old content is kept, as the
engine keeps its copies. Commands left running in the background are not followed.

Small files that git ignores are recorded too: a key or a local setting (.env) has no other copy.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid

IGNORED = (".git/", "node_modules/", ".venv/", "venv/", "__pycache__/", ".mypy_cache/", ".pytest_cache/",
           ".tox/", "dist/", "build/", ".next/", "target/", "*.pyc", ".DS_Store")
SKIP_DIRECTORIES = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".tox",
                    "dist", "build", ".next", "target"}
# Of what git ignores, this is made anew by itself and nobody misses it.
REMADE = re.compile(r"(?i)(?:thumbs\.db|desktop\.ini|nohup\.out|\.(?:eslint|stylelint)cache|\.coverage(?:\..*)?|coverage\.xml|"
                    r".*\.(?:log(?:\.\d+)?|py[cod]|o|obj|class|pdb|ilk|tsbuildinfo|pid|sw[op]|te?mp|cache))")
REMADE_FOLDERS = SKIP_DIRECTORIES | {"coverage", "htmlcov", "logs", "test-results", "playwright-report", "obj", "Pods", "DerivedData",
                                     ".agent_sim", ".cache", ".ruff_cache", ".gradle", ".terraform", ".turbo", ".nuxt", ".svelte-kit", ".vs"}
# The rest of it is copied while it is small; a folder ignored as a whole is taken whole or not at all.
ASIDE_SIZE, ASIDE_FILES, ASIDE_TOTAL, FOLDER_FILES = 1_000_000, 500, 20_000_000, 100
LOOK_AGAIN = 30  # seconds before the project is looked through for new ones


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


class CommandSnapshots:
    def __init__(self, project, runtime, max_files=20000):
        self.project = Path(project)
        self.folder = Path(runtime) / "core" / "shadow.git"
        self.copies = Path(runtime) / "core" / "command-backups"
        self.max_files = int(max_files)
        self.git = shutil.which("git")
        self.lock = threading.Lock()
        self.before = {}  # the command's arguments -> (the tree recorded before it, when)
        self.aside = None  # files git ignores that are recorded all the same; None: not read yet
        self.left_out = set()  # and those that are not: they were there before the command
        self.looked = float("-inf")
        self.unread = set()  # files that could not be read before the command
        self.writes = []
        self.usable = None  # None: not checked yet
        self.missed = False  # a command of this turn whose changes could not be looked for
        self.told = None  # hears the command's line and what each file was and is (layer_events.py)

    # git, kept to the chat's own repository and away from the project's ------------------------------
    def run(self, *arguments, feed=None):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(GIT_DIR=str(self.folder), GIT_WORK_TREE=str(self.project),
                           GIT_INDEX_FILE=str(self.folder / "index"), GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
        return subprocess.run([self.git, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.quotepath=off",
                               "-c", "core.fsmonitor=false", *arguments], cwd=str(self.project), env=environment,
                              capture_output=True, timeout=120, **({"input": feed} if feed is not None else {"stdin": subprocess.DEVNULL}),
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def call(self, *arguments, data=False, feed=None):
        done = self.run(*arguments, feed=feed)
        if done.returncode:
            raise RuntimeError((done.stderr or b"").decode("utf-8", "replace").strip()[-300:] or "git failed")
        return done.stdout if data else done.stdout.decode("utf-8", "replace")

    def add(self, *words, options=(), feed=None):
        """git add, past any file that cannot be read (a program holds it, it belongs to somebody else): one
        such file must not leave the whole project without copies. Returns these files."""
        done = self.run(*options, "add", "--ignore-errors", *words, feed=feed)
        said = (done.stderr or b"").decode("utf-8", "replace")
        if done.returncode not in (0, 1):
            raise RuntimeError(said.strip()[-300:] or "git failed")
        return set(re.findall(r'open\("(.+)"\)', said))

    def small_enough(self):
        """Not for a folder with more files than the limit: recording it would slow every command."""
        count = 0
        for _root, folders, files in os.walk(self.project):
            folders[:] = [name for name in folders if name not in SKIP_DIRECTORIES]
            count += len(files)
            if count > self.max_files:
                return False
        return True

    def ready(self):
        if self.usable is None:
            self.usable = bool(self.git) and self.project.is_dir() and self.small_enough()
            if self.usable and not (self.folder / "HEAD").is_file():
                try:
                    self.folder.mkdir(parents=True, exist_ok=True)
                    self.folder.chmod(0o700)  # it holds copies of private files
                    self.call("init", "-q")
                    (self.folder / "info").mkdir(exist_ok=True)
                    (self.folder / "info" / "exclude").write_text("\n".join(IGNORED) + "\n", encoding="utf-8")
                    # Bytes as they are: no line-ending conversion, no filters of the project's .gitattributes.
                    (self.folder / "info" / "attributes").write_text("* -text -filter -diff -merge\n", encoding="utf-8")
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    self.usable = False
        return self.usable

    def record(self, look=False):
        # Every git call here runs under self.lock, one at a time: a lock file found now was left by a
        # git process that was killed (a stop, the engine closing), and would refuse every later copy.
        (self.folder / "index.lock").unlink(missing_ok=True)
        # The chat's first record holds every file. Written as one pack and not as a file for each, it takes
        # a sixth of the time: 24 s became 4 in a project of ten thousand files.
        first = not (self.folder / "index").is_file()
        unread = self.add("-A", "--", ".", options=("-c", "core.bigFileThreshold=1") if first else ())
        if look:
            self.unread = unread
        if look and (first or time.monotonic() - self.looked > LOOK_AGAIN):
            try:
                self.set_aside()
                self.looked = time.monotonic()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass  # the project's own files are recorded all the same
        return self.call("write-tree").strip()

    def record_before(self):
        """The tree before a command, and when it was taken."""
        started = time.time()
        return self.record(look=True), started

    def set_aside(self):
        """Record the small files git ignores as well, and let go of those that have grown."""
        note = self.folder / "aside.json"  # git itself is slow to say which of its files an ignore list names
        if self.aside is None:
            self.aside = set(json.loads(note.read_text(encoding="utf-8"))) if note.is_file() else set()
        found = set()
        listed = set(filter(None, self.call("ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").split("\0")))
        for name in listed:
            if name.endswith("/"):
                found.update(self.small_folder(name))
            elif not REMADE.fullmatch(name.rsplit("/", 1)[-1]):
                found.add(name)
        kept = self.aside - found  # one that was gone and is back has left the record meanwhile
        wanted, total = set(), 0
        for size, name in sorted((self.size_of(name), name) for name in kept | found):
            total += size
            if size > ASIDE_SIZE or total > ASIDE_TOTAL or len(wanted) >= ASIDE_FILES:
                break
            wanted.add(name)
        gone, new = ("".join(name + "\0" for name in sorted(names)).encode("utf-8") for names in (kept - wanted, wanted - kept))
        if gone:
            self.call("update-index", "--force-remove", "-z", "--stdin", feed=gone)
        if new:
            wanted -= self.add("-f", "--pathspec-from-file=-", "--pathspec-file-nul", options=("--literal-pathspecs",), feed=new)
        if wanted != self.aside:
            note.write_text(json.dumps(sorted(wanted), ensure_ascii=False), encoding="utf-8")
        self.aside, self.left_out = wanted, (listed | kept) - wanted

    def size_of(self, name):
        try:
            return os.lstat(self.project / name).st_size
        except OSError:
            return ASIDE_SIZE + 1  # gone, or a name that cannot be read: not taken

    def small_folder(self, name):
        """The files of a folder that git ignores as a whole: a few keys or notes, no cache and no repository of its own."""
        top, found = self.project / name, []
        if REMADE_FOLDERS.intersection(name.split("/")) or top.is_symlink() or top.is_junction():
            return found
        for root, folders, files in os.walk(top):
            if ".git" in folders or ".git" in files:
                return []
            folders[:] = [folder for folder in folders if folder not in REMADE_FOLDERS]
            found += [Path(root, file).relative_to(self.project).as_posix() for file in files if not REMADE.fullmatch(file)]
            if len(found) > FOLDER_FILES:
                return []
        return found

    def was_there(self, name):
        """Not made by the command, though the record knows it only since: a file that could not be read until then, or
        one git ignored until the command changed .gitignore (git checkout may)."""
        parts = name.split("/")
        return name in self.unread or name in self.left_out or any("/".join(parts[:count]) + "/" in self.left_out for count in range(1, len(parts)))

    # Around run_command ----------------------------------------------------------------------------
    @staticmethod
    def key(args):
        return json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)

    @staticmethod
    def followed(payload):
        args = payload.get("args") or {}
        # The chat's console runs commands too: what they change belongs to the turn as well.
        return payload.get("name") in ("run_command", "terminal_run") and not args.get("background")

    @staticmethod
    def later(work):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return work()
        return asyncio.to_thread(work)

    def pre_tool_use(self, payload):
        if not self.followed(payload):
            return None

        def before():
            with self.lock:
                try:
                    if self.ready():
                        # The newest record for these arguments: one left by a call refused before it ran is replaced.
                        self.before[self.key(payload.get("args"))] = self.record_before()
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    self.missed = True  # no copy this time; the command itself goes ahead
            return None
        return self.later(before)

    def waited(self, args):
        """The command waited for the user's answer. What changed in the folder meanwhile (another
        chat's work, the user's own) is not the command's: the tree before it is recorded again."""
        key = self.key(args)
        with self.lock:
            if key not in self.before:
                return
            try:
                self.before[key] = self.record_before()
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass

    def post_tool_use(self, payload, anchor=None):
        if not self.followed(payload):
            return None

        def after():
            with self.lock:
                before, started = self.before.pop(self.key(payload.get("args")), None) or ("", 0)
                if not before:
                    self.missed = True
                    return None
                try:
                    after = self.record()
                    if after != before:
                        self.keep(before, after, anchor() if callable(anchor) else anchor, self.line_of(payload.get("args")), started)
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    self.missed = True
            return None
        return self.later(after)

    def finish(self, anchor=None):
        """At the turn's end: a command that was stopped never reached post_tool_use, yet what it
        changed until then belongs to the turn too, so that "revert this turn" covers it."""
        with self.lock:
            left, self.before = list(self.before.items()), {}
            for key, (before, started) in left:
                try:
                    after = self.record()
                    if after != before:
                        self.keep(before, after, anchor, self.line_of(json.loads(key)), started)
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    pass

    @staticmethod
    def line_of(args):
        """The command itself: the turn's facts tell by it which of its calls changed a file."""
        return str((args or {}).get("cmd_command") or (args or {}).get("command") or "")[:2000]

    def written_by_tools(self, since):
        """(path, digest) of what the file tools of this chat (its subagents') and of the other chats wrote since then."""
        found = set()
        for index in self.folder.parents[2].glob("*/core/file-history/index.json"):
            try:
                if index.stat().st_mtime >= since - 2:  # some file systems keep whole or even seconds only
                    found.update((os.path.normcase(row["path"]), row["after_hash"]) for row in json.loads(index.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError):
                continue  # being written this very moment
        return found

    def keep(self, before, after, anchor, by="", since=0):
        """The files the command changed, each with its content before (none for a new file)."""
        listing = self.call("diff-tree", "-r", "--no-renames", "--name-status", "-z", before, after)
        parts = [part for part in listing.split("\0") if part]
        self.copies.mkdir(parents=True, exist_ok=True)
        self.copies.chmod(0o700)
        by_tools, changed, seen = self.written_by_tools(since), [], []
        for status, name in zip(parts[0::2], parts[1::2]):
            path = self.project / name
            if (status == "A" and self.was_there(name)) or (status == "M" and name in self.unread):
                continue  # not made by the command, or nobody can say what it was before
            current = path.read_bytes() if path.is_file() else None
            if by_tools and (os.path.normcase(str(path.resolve())), digest(current)) in by_tools:
                continue  # written beside the command, by a file tool that keeps its own copy
            changed.append(path)
            if current is None and name in (self.aside or ()):
                self.looked = float("-inf")  # it left the record; put back in a moment, it is to be followed again
            backup, data = "", None
            if status != "A":
                data = self.call("cat-file", "blob", f"{before}:{name}", data=True)
                copy = self.copies / (uuid.uuid4().hex + ".bak")
                copy.write_bytes(data)
                backup = str(copy)
            # "command": found by comparing the folder before and after a command, so it may hold a
            # change someone else made meanwhile (the user's editor, another chat's command).
            self.writes.append({"path": str(path), "backup": backup, "after_hash": digest(current), "anchor": anchor,
                                "command": True, "by": by, **({"ignored": True} if name in (self.aside or ()) else {})})
            if name not in (self.aside or ()):
                seen.append((path, data, current))
        from agent_sim.tools.file_tools import forget_files
        forget_files(changed)  # no news to the agent whose command it was
        if self.told is not None:
            self.told(by, seen)

    def take(self):
        writes, self.writes = self.writes, []
        return writes
