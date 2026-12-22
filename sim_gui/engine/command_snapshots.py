"""Copies of the files a console command changes, so "revert this turn" puts them back too
(Settings -> Agent; on by default where git is installed).

The engine keeps a copy before each write of its file tools, but a command (a formatter, a
code generator, git checkout) changes files it never sees. Before run_command the app records
the project's files in a hidden git repository of the chat's own (in its engine folder: the
project's own .git is never touched, and the project needs no git of its own); after the command,
the files that changed are compared with that record and their old content is kept, as the
engine keeps its copies. Commands left running in the background are not followed.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import uuid

IGNORED = (".git/", "node_modules/", ".venv/", "venv/", "__pycache__/", ".mypy_cache/", ".pytest_cache/",
           ".tox/", "dist/", "build/", ".next/", "target/", "*.pyc", ".DS_Store")
SKIP_DIRECTORIES = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".tox",
                    "dist", "build", ".next", "target"}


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
        self.before = {}  # the command's arguments -> the tree recorded before it
        self.writes = []
        self.usable = None  # None: not checked yet
        self.missed = False  # a command of this turn whose changes could not be looked for

    # git, kept to the chat's own repository and away from the project's ------------------------------
    def call(self, *arguments, data=False, timeout=120):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(GIT_DIR=str(self.folder), GIT_WORK_TREE=str(self.project),
                           GIT_INDEX_FILE=str(self.folder / "index"), GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
        done = subprocess.run([self.git, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.quotepath=off",
                               "-c", "core.fsmonitor=false", *arguments], cwd=str(self.project), env=environment,
                              capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if done.returncode:
            raise RuntimeError((done.stderr or b"").decode("utf-8", "replace").strip()[-300:] or "git failed")
        return done.stdout if data else done.stdout.decode("utf-8", "replace")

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
                    self.call("init", "-q")
                    (self.folder / "info").mkdir(exist_ok=True)
                    (self.folder / "info" / "exclude").write_text("\n".join(IGNORED) + "\n", encoding="utf-8")
                    # Bytes as they are: no line-ending conversion, no filters of the project's .gitattributes.
                    (self.folder / "info" / "attributes").write_text("* -text -filter -diff -merge\n", encoding="utf-8")
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    self.usable = False
        return self.usable

    def record(self):
        # Every git call here runs under self.lock, one at a time: a lock file found now was left by a
        # git process that was killed (a stop, the engine closing), and would refuse every later copy.
        (self.folder / "index.lock").unlink(missing_ok=True)
        self.call("add", "-A", "--ignore-errors", "--", ".")
        return self.call("write-tree").strip()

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
                        self.before[self.key(payload.get("args"))] = [self.record()]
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
                self.before[key] = [self.record()]
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass

    def post_tool_use(self, payload, anchor=None):
        if not self.followed(payload):
            return None

        def after():
            with self.lock:
                trees = self.before.pop(self.key(payload.get("args")), None) or []
                if not trees:
                    self.missed = True
                    return None
                before = trees[0]
                try:
                    after = self.record()
                    if after != before:
                        self.keep(before, after, anchor() if callable(anchor) else anchor, self.line_of(payload.get("args")))
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    self.missed = True
            return None
        return self.later(after)

    def finish(self, anchor=None):
        """At the turn's end: a command that was stopped never reached post_tool_use, yet what it
        changed until then belongs to the turn too, so that "revert this turn" covers it."""
        with self.lock:
            left, self.before = list(self.before.items()), {}
            for key, trees in left:
                if not trees:
                    continue
                try:
                    after = self.record()
                    if after != trees[0]:
                        self.keep(trees[0], after, anchor, self.line_of(json.loads(key)))
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    pass

    @staticmethod
    def line_of(args):
        """The command itself: the turn's facts tell by it which of its calls changed a file."""
        return str((args or {}).get("cmd_command") or (args or {}).get("command") or "")[:2000]

    def keep(self, before, after, anchor, by=""):
        """The files the command changed, each with its content before (none for a new file)."""
        listing = self.call("diff-tree", "-r", "--no-renames", "--name-status", "-z", before, after)
        parts = [part for part in listing.split("\0") if part]
        self.copies.mkdir(parents=True, exist_ok=True)
        for status, name in zip(parts[0::2], parts[1::2]):
            path = self.project / name
            backup = ""
            if status != "A":
                data = self.call("cat-file", "blob", f"{before}:{name}", data=True)
                copy = self.copies / (uuid.uuid4().hex + ".bak")
                copy.write_bytes(data)
                backup = str(copy)
            current = path.read_bytes() if path.is_file() else None
            # "command": found by comparing the folder before and after a command, so it may hold a
            # change someone else made meanwhile (the user's editor, another chat).
            self.writes.append({"path": str(path), "backup": backup, "after_hash": digest(current), "anchor": anchor,
                                "command": True, "by": by})

    def take(self):
        writes, self.writes = self.writes, []
        return writes
