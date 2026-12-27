"""Copies of the files a console command changes, so "revert this turn" puts them back too
(Settings -> Agent; on by default where git is installed).

The engine keeps a copy before each write of its file tools, but a command (a formatter, a
code generator, git checkout) changes files it never sees. Before run_command the app records
the project's files in a hidden git repository of the chat's own (in its engine folder: the
project's own .git is never touched, and the project needs no git of its own); after the command,
the files that changed are compared with that record and their old content is kept, as the
engine keeps its copies. Commands left running in the background are not followed.

A repository inside the project (a submodule, a clone, a folder of several projects) has a record of
its own, for git takes such a folder as one link and none of its files; so has every other folder of the
workspace. What cannot be put back all the same is told with the turn (beyond), before anybody presses.

Small files that git ignores are recorded too: a key or a local setting (.env) has no other copy.

Whether anything changed is seen in one walk over the names, sizes and times of the files, and only a
folder that looks different is asked of git: most commands change nothing.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import uuid

from agent_sim.core.taking_back import LINK, content, digest

IGNORED = (".git/", "node_modules/", ".venv/", "venv/", "__pycache__/", ".mypy_cache/", ".pytest_cache/",
           ".tox/", "dist/", "build/", ".next/", "target/", "*.pyc", ".DS_Store")
SKIP_DIRECTORIES = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".tox",
                    "dist", "build", ".next", "target"}
# Of what git ignores, this is made anew by itself and nobody misses it.
REMADE = re.compile(r"(?i)(?:thumbs\.db|desktop\.ini|nohup\.out|\.(?:eslint|stylelint)cache|\.coverage(?:\..*)?|coverage\.xml|"
                    r".*\.(?:log(?:\.\d+)?|py[cod]|o|obj|class|pdb|ilk|tsbuildinfo|pid|sw[op]|te?mp|cache))")
# A repository in one of these is somebody's download.
CACHES = {".agent_sim", ".cache", ".ruff_cache", ".gradle", ".terraform", ".turbo", ".nuxt", ".svelte-kit", ".vs", "Pods", "DerivedData"}
REMADE_FOLDERS = SKIP_DIRECTORIES | CACHES | {"coverage", "htmlcov", "logs", "test-results", "playwright-report", "obj"}
# The rest of it is copied while it is small; a folder ignored as a whole is taken whole or not at all.
ASIDE_SIZE, ASIDE_FILES, ASIDE_TOTAL, FOLDER_FILES = 1_000_000, 500, 20_000_000, 100
LOOK_AGAIN = 30  # seconds before the project is looked through for new ones
REPOSITORIES = 40  # inside one folder; each is a git of its own to start
AT_ONCE = 64  # contents read of one git
FAULTS = (RuntimeError, OSError, subprocess.SubprocessError)


@dataclass
class Seen:
    """What one walk found of a folder that has a record of its own."""
    stamp: int | None = 0  # of each file its name, size and time; None: only git can tell whether something changed
    names: int = 0
    outside: list = field(default_factory=list)  # repositories inside it


@dataclass
class Look:
    seen: dict = field(default_factory=dict)  # {folder with a record: Seen}
    files: set = field(default_factory=set)
    folders: set = field(default_factory=set)
    modes: dict = field(default_factory=dict)  # of the files that are private or can be run
    at: float = 0.0
    trees: dict = field(default_factory=dict)  # {folder: the tree git has of it}

    def had(self, path) -> bool:
        """Whether a file was there. Its name may come from git: written with other slashes, letters of another case."""
        if not hasattr(self, "_plain"):
            self._plain = {self.plain(one) for one in self.files}
        return self.plain(path) in self._plain

    @staticmethod
    def plain(path) -> str:
        return os.path.normcase(unicodedata.normalize("NFC", str(path)))


class Record:
    """One folder's files in a hidden git of the chat's own, kept apart from the folder's own git."""

    def __init__(self, git, top, folder):
        self.git, self.top, self.folder = git, Path(top), Path(folder)
        self.aside = None  # files git ignores that are recorded all the same; None: not read yet
        self.looked, self.looked_names = float("-inf"), None
        self.unread = set()  # files that could not be read before the command
        self.outside = None  # repositories inside, left to records of their own; None: not read yet
        self.tree, self.stamp = "", None  # what was recorded last, and what the folder looked like then

    def run(self, *arguments, feed=None):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        top = self.top if self.top.is_dir() else self.folder  # the command deleted it: what was in it is asked for all the same
        environment.update(GIT_DIR=str(self.folder), GIT_WORK_TREE=str(top),
                           GIT_INDEX_FILE=str(self.folder / "index"), GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
        return subprocess.run([self.git, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.quotepath=off",
                               "-c", "core.fsmonitor=false", *arguments], cwd=str(top), env=environment,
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

    def begin(self):
        if (self.folder / "HEAD").is_file():
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        self.folder.chmod(0o700)  # it holds copies of private files
        self.call("init", "-q")
        (self.folder / "info").mkdir(exist_ok=True)
        # Bytes as they are: no line-ending conversion, no filters of the project's .gitattributes.
        (self.folder / "info" / "attributes").write_text("* -text -filter -diff -merge\n", encoding="utf-8")

    def leave_out(self, outside):
        """The repositories inside have records of their own: here they would be one link each, or stop git ("does not have a commit")."""
        names = sorted(path.relative_to(self.top).as_posix() for path in outside)
        note = self.folder / "outside.json"
        if self.outside is None and note.is_file():
            self.outside = json.loads(note.read_text(encoding="utf-8"))
        if names == self.outside:
            return
        lines = [*IGNORED, *("/" + re.sub(r"([\\*?\[\]])", r"\\\1", name) + "/" for name in names)]
        (self.folder / "info" / "exclude").write_text("\n".join(lines) + "\n", encoding="utf-8")
        new = [name for name in names if name not in (self.outside or ())]
        if new and (self.folder / "index").is_file():
            self.call("--literal-pathspecs", "rm", "-r", "-q", "-f", "--cached", "--ignore-unmatch", "--pathspec-from-file=-", "--pathspec-file-nul",
                      feed="".join(name + "\0" for name in new).encode("utf-8"))
        note.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
        self.outside = names

    def known(self, seen, look=False) -> bool:
        """Whether the last record still holds."""
        return bool(self.tree) and seen.stamp is not None and seen.stamp == self.stamp and not self.unread and (not look or seen.names == self.looked_names)

    def record(self, seen, look=False):
        if self.known(seen, look):
            return self.tree
        self.begin()
        # One git at a time works in here: a lock file found now was left by a git process that was
        # killed (a stop, the engine closing), and would refuse every later copy.
        (self.folder / "index.lock").unlink(missing_ok=True)
        self.leave_out(seen.outside)
        # The chat's first record holds every file. Written as one pack and not as a file for each, it takes
        # a sixth of the time: 24 s became 4 in a project of ten thousand files.
        first = not (self.folder / "index").is_file()
        unread = self.add("-A", "--", ".", options=("-c", "core.bigFileThreshold=1") if first else ())
        if look:
            self.unread = unread
        if look and (first or seen.names != self.looked_names or time.monotonic() - self.looked > LOOK_AGAIN):
            try:
                self.set_aside()
                self.looked, self.looked_names = time.monotonic(), seen.names
            except FAULTS:
                pass  # the project's own files are recorded all the same
        self.tree = self.call("write-tree").strip()
        self.stamp = seen.stamp
        return self.tree

    def set_aside(self):
        """Record the small files git ignores as well, and let go of those that have grown."""
        note = self.folder / "aside.json"  # git itself is slow to say which of its files an ignore list names
        if self.aside is None:
            self.aside = set(json.loads(note.read_text(encoding="utf-8"))) if note.is_file() else set()
        found = set()
        for name in filter(None, self.call("ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z").split("\0")):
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
        self.aside = wanted

    def size_of(self, name):
        try:
            return os.lstat(self.top / name).st_size
        except OSError:
            return ASIDE_SIZE + 1  # gone, or a name that cannot be read: not taken

    def small_folder(self, name):
        """The files of a folder that git ignores as a whole: a few keys or notes, no cache and no repository of its own."""
        top, found = self.top / name, []
        if REMADE_FOLDERS.intersection(name.split("/")) or top.is_symlink() or top.is_junction():
            return found
        for root, folders, files in os.walk(top):
            if ".git" in folders or ".git" in files:
                return []
            folders[:] = [folder for folder in folders if folder not in REMADE_FOLDERS]
            found += [Path(root, file).relative_to(self.top).as_posix() for file in files if not REMADE.fullmatch(file)]
            if len(found) > FOLDER_FILES:
                return []
        return found

    def changes(self, before, after):
        """[(name, the blob it was, whether that was a link)] between two trees; no blob: it was not there. after "": nothing is left."""
        if after:
            parts = self.call("diff-tree", "-r", "--no-renames", "--raw", "-z", before, after).split("\0")
            rows = [(name, *row.lstrip(":").split()[:3:2]) for row, name in zip(parts[0::2], parts[1::2])]
        else:
            rows = [(name, row.split()[0], row.split()[2]) for row, _, name in (line.partition("\t") for line in
                                                                                self.call("ls-tree", "-r", "-z", before).split("\0")) if name]
        return [(name, "" if mode == "000000" else blob, mode == "120000") for name, mode, blob in rows if mode != "160000"]

    def contents(self, blobs):
        """{blob: its bytes}, all of one git."""
        found = {}
        said = self.call("cat-file", "--batch", data=True, feed="".join(blob + "\n" for blob in blobs).encode()) if blobs else b""
        at = 0
        while at < len(said):
            head, at = said[at:said.index(b"\n", at)].split(), said.index(b"\n", at) + 1
            if len(head) == 3:  # "<blob> missing" otherwise
                size = int(head[2])
                found[head[0].decode()] = said[at:at + size]
                at += size + 1
        return found


class CommandSnapshots:
    def __init__(self, project, runtime, max_files=20000, folders=()):
        self.project = Path(project)
        self.core = Path(runtime) / "core"
        self.copies = self.core / "command-backups"
        self.max_files = int(max_files)
        self.git = shutil.which("git")
        self.lock = threading.Lock()
        self.tops = [self.project]
        for folder in map(Path, folders):
            if not any(folder.is_relative_to(top) for top in self.tops):
                self.tops.append(folder)
        self.main = Record(self.git, self.project, self.core / "shadow.git")
        self.records = {self.project: self.main}
        self.left = {}  # {folder: why its files are not recorded}, for as long as this engine runs
        self.before = {}  # the command's arguments -> what there was before it (Look)
        self.writes = []
        self.missed = False  # a command of this turn whose changes could not be looked for
        self.beyond = {}  # {folder: why this turn's commands in it are not put back}
        self.told = None  # hears the command's line and what each file was and is (layer_events.py)

    @property
    def usable(self):
        """Whether what commands change in the project is seen; None: no command has run yet."""
        return False if self.project in self.left else True if self.main.tree else None

    # What there is -----------------------------------------------------------------------------------
    def look(self) -> Look:
        now = Look(at=time.time())
        for top in self.tops:
            if top not in self.left:
                why = "git" if not self.git else "gone" if not top.is_dir() else "" if self.walk(top, now) else "large"
                if why:
                    self.left[top] = why
                    now.seen = {folder: seen for folder, seen in now.seen.items() if folder != top and top not in folder.parents}
        return now

    def walk(self, top, now) -> bool:
        """Every file under top into now. False: there are more of them than the limit, and recording them would slow every command."""
        others = {str(one) for one in self.tops if one != top}
        now.seen[top] = Seen()
        count, repositories, stack = 0, 0, [(str(top), top)]
        while stack:
            folder, root = stack.pop()
            try:
                with os.scandir(folder) as rows:
                    rows = list(rows)
            except OSError:
                now.seen[root].stamp = None
                continue
            if folder != str(top) and any(row.name == ".git" for row in rows):
                now.seen[root].outside.append(Path(folder))
                if not CACHES.isdisjoint(Path(folder).relative_to(top).parts):
                    continue
                repositories += 1
                if repositories > REPOSITORIES:
                    return False
                root = Path(folder)
                now.seen[root] = Seen()
            now.folders.add(folder)
            seen, stamp, names = now.seen[root], 0, 0
            for row in rows:
                try:
                    if row.is_junction():
                        seen.stamp = None  # git goes in there, a walk may never come out
                    elif row.is_dir(follow_symlinks=False):
                        if row.name in SKIP_DIRECTORIES:
                            continue
                        if row.path in others:
                            seen.outside.append(Path(row.path))
                        else:
                            stack.append((row.path, root))
                    else:
                        told = row.stat(follow_symlinks=False)
                        count += 1
                        now.files.add(row.path)
                        names ^= hash(row.path)
                        stamp ^= hash((row.path, told.st_size, told.st_mtime_ns, told.st_mode, told.st_ctime_ns if os.name != "nt" else 0))
                        if os.name != "nt" and told.st_mode & 0o777 not in (0o644, 0o664):
                            now.modes[row.path] = told.st_mode & 0o777
                except OSError:
                    seen.stamp = None
            seen.names ^= names
            if seen.stamp is not None:
                seen.stamp ^= stamp
            if count > self.max_files:
                return False
        return True

    def recorded(self, look=False) -> Look:
        """What there is now, with the tree of every folder. A folder git could not record is left out of the trees."""
        now = self.look()
        work = []
        for root, seen in now.seen.items():
            record = self.records.get(root)
            if record is None:
                name = hashlib.sha256(os.path.normcase(str(root)).encode("utf-8", "surrogatepass")).hexdigest()[:16]
                record = self.records[root] = Record(self.git, root, self.core / f"shadow-{name}.git")
            if record.known(seen, look):
                now.trees[root] = record.tree
            else:
                work.append((root, record, seen))

        def one(row):
            root, record, seen = row
            try:
                return root, record.record(seen, look)
            except FAULTS:
                return root, ""
        if len(work) > 1:
            with ThreadPoolExecutor(min(4, len(work))) as pool:
                done = list(pool.map(one, work))
        else:
            done = [one(row) for row in work]
        for root, tree in done:
            if tree:
                now.trees[root] = tree
        return now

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
                    # The newest record for these arguments: one left by a call refused before it ran is replaced.
                    self.before[self.key(payload.get("args"))] = self.recorded(look=True)
                except FAULTS:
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
                self.before[key] = self.recorded(look=True)
            except FAULTS:
                pass

    def post_tool_use(self, payload, anchor=None):
        if not self.followed(payload):
            return None

        def after():
            with self.lock:
                before = self.before.pop(self.key(payload.get("args")), None)
                if before is None:
                    self.missed = True
                    return None
                try:
                    self.compare(before, anchor() if callable(anchor) else anchor, self.line_of(payload.get("args")))
                except FAULTS:
                    self.missed = True
            return None
        return self.later(after)

    def finish(self, anchor=None):
        """At the turn's end: a command that was stopped never reached post_tool_use, yet what it
        changed until then belongs to the turn too, so that "revert this turn" covers it."""
        with self.lock:
            left, self.before = list(self.before.items()), {}
            for key, before in left:
                try:
                    self.compare(before, anchor, self.line_of(json.loads(key)))
                except FAULTS:
                    pass

    def begin_turn(self):
        self.before.clear()  # a command refused last turn left its record behind
        self.missed, self.beyond = False, {}

    @staticmethod
    def line_of(args):
        """The command itself: the turn's facts tell by it which of its calls changed a file."""
        return str((args or {}).get("cmd_command") or (args or {}).get("command") or "")[:2000]

    def written_by_tools(self, since):
        """(path, digest) of what the file tools of this chat (its subagents') and of the other chats wrote since then."""
        found = set()
        for index in self.core.parents[1].glob("*/core/file-history/index.json"):
            try:
                if index.stat().st_mtime >= since - 2:  # some file systems keep whole or even seconds only
                    found.update((os.path.normcase(row["path"]), row["after_hash"]) for row in json.loads(index.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError):
                continue  # being written this very moment
        return found

    def compare(self, before, anchor, by=""):
        """What the command changed since before, in every folder there is a record of."""
        now = self.recorded()
        self.beyond.update({top: why for top, why in self.left.items() if why != "gone"})
        was, made = {}, []  # {file: (its record, its blob, name, a link)}; files that are new
        for root, tree in before.trees.items():
            record, after = self.records[root], now.trees.get(root, "")
            if root in now.seen and not after:
                self.beyond[root] = "failed"
            elif after != tree:
                if root not in now.seen and root not in self.left:
                    self.beyond[root] = "history"  # its own git is gone: the files come back, the commits do not
                for name, blob, link in record.changes(tree, after):
                    if blob:
                        was[root / name] = record, blob, name, link
                    else:
                        made.append((root / name, record, name))
        for root in before.seen:
            if root not in before.trees:
                self.beyond[root] = "failed"
        for root in now.seen:
            if root not in before.seen and not any(Path(one).is_relative_to(root) for one in before.files):
                self.beyond[root] = "made"  # a clone: it stays where the command put it
        for path in self.lost(before, now, was):
            self.beyond[path] = "lost"
        if was or made:
            self.keep(was, made, before, anchor, by)

    def lost(self, before, now, was) -> list:
        """What is not there any more and has no copy: git ignores it, and it is too large to be recorded all the same.
        A folder that went, or a few files of one, are one place."""
        copied = {str(path) for path in was}
        places = {}
        for name in before.files - now.files:
            path = Path(name)
            top = max((one for one in self.tops if path.is_relative_to(one)), key=lambda one: len(one.parts))
            if name in copied or top in self.left or REMADE.fullmatch(path.name) or not REMADE_FOLDERS.isdisjoint(path.relative_to(top).parts):
                continue
            gone = next((one for one in reversed(path.parents) if str(one) in before.folders and str(one) not in now.folders), None)
            places.setdefault(gone or path.parent, []).append(path if gone is None else gone)
        return sorted({one for folder, found in places.items() for one in (found if len(found) < 4 else [found[0] if found[0] == folder else folder])})[:20]

    def keep(self, was, made, before, anchor, by):
        """The files the command changed, each with its content before (none for a new file)."""
        self.copies.mkdir(parents=True, exist_ok=True)
        self.copies.chmod(0o700)
        by_tools, changed, seen = self.written_by_tools(before.at), [], []

        def add(path, record, name, data, more):
            current = content(path)
            if data == current or by_tools and (os.path.normcase(str(path.resolve())), digest(current)) in by_tools:
                return  # as it was, or written beside the command by a file tool that keeps its own copy
            changed.append(path)
            backup, aside = "", name in (record.aside or ())
            if current is None and aside:
                record.looked_names = None  # it left the record; put back in a moment, it is to be followed again
            if data is not None:
                copy = self.copies / (uuid.uuid4().hex + ".bak")
                copy.write_bytes(data)
                if str(path) in before.modes:
                    copy.chmod(before.modes[str(path)])
                backup = str(copy)
            # "command": found by comparing the folder before and after a command, so it may hold a
            # change someone else made meanwhile (the user's editor, another chat's command).
            self.writes.append({"path": str(path), "backup": backup, "after_hash": digest(current), "anchor": anchor,
                                "command": True, "by": by, **({"ignored": True} if aside else {}), **more})
            if not aside:
                seen.append((path, data, current))
        for path, record, name in made:
            # Not made by the command, though the record knows it only since: git ignored it until the command changed
            # .gitignore (git checkout may), it could not be read until then, or its folder has another git now.
            if path not in was and not before.had(path):
                new = next((str(one) for one in reversed(path.parents) if one.is_relative_to(record.top) and str(one) not in before.folders), "")
                add(path, record, name, None, {"folder": new} if new else {})
        rows = [(path, row) for path, row in was.items() if row[2] not in row[0].unread]  # else nobody can say what it was
        for at in range(0, len(rows), AT_ONCE):
            some, found = rows[at:at + AT_ONCE], {}
            for record in {id(row[0]): row[0] for _path, row in some}.values():
                found[id(record)] = record.contents([row[1] for _path, row in some if row[0] is record])
            for path, (record, blob, name, link) in some:
                data = found[id(record)].get(blob)
                if data is not None:
                    add(path, record, name, LINK + data if link else data, {})
        from agent_sim.tools.file_tools import forget_files
        forget_files(changed)  # no news to the agent whose command it was
        if self.told is not None and seen:
            self.told(by, seen)

    def take(self):
        writes, self.writes = self.writes, []
        return writes
