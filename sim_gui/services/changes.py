"""Session-relative changes, including pre-existing Git changes and non-Git projects.

The baseline is captured once, before the first agent turn, and never written to
the working tree. Counts describe the diff against that baseline, not against HEAD.

In a Git repository the baseline is what Git has already: the list of its files with
the names of their contents (base.lst), and copies only of those that were changed or
new when the chat began. No file is read for it, however many there are; a fresh copy
of a project (a chat on a branch of its own) used to be read whole, and every file of
it looked through by the antivirus on the way. Elsewhere the files are copied, all
into one file (base.pack).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import threading

from agent_sim.core.text_files import decode, is_binary
from .settings import atomic_json
from .workspace import SKIP as FOLDERS, git

SKIP = FOLDERS | {".agent_sim"}  # what the agent deleted lies there, in the project itself
MAX_BYTES = 2 * 1024 * 1024
MAX_TOTAL = 48 * 1024 * 1024
MAX_FILES = 6000
MAX_LISTED = 200_000  # files Git tells of


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def counts(before: str, after: str) -> dict:
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    result = {"added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0,
              "old_chars": len(before), "new_chars": len(after)}
    for tag, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        result["removed"] += b - a
        result["added"] += d - c
        left, right = "".join(old[a:b]), "".join(new[c:d])
        for operation, i, j, k, l in difflib.SequenceMatcher(None, left, right, autojunk=True).get_opcodes():
            if operation != "equal":
                result["chars_removed"] += j - i
                result["chars_added"] += l - k
    return result


def one_way(old: bytes, new: bytes) -> bytes:
    """A content from Git with the line ends most lines of the file have in the folder: Git may write \\r\\n there and keep \\n."""
    if b"\0" in old[:8192] or b"\0" in new[:8192] or b"\r\n" in old or new.count(b"\r\n") * 2 <= new.count(b"\n"):
        return old
    return old.replace(b"\n", b"\r\n")


class ChangeTracker:
    def __init__(self, project: str | Path, runtime: str | Path):
        self.project = Path(project).resolve()
        self.root = Path(runtime).resolve() / "baseline"
        self.index_path = self.root / "index.json"
        self.excluded = [self.root.parent]
        if self.root.parent.parent.name == "runtime":
            self.excluded.append(self.root.parent.parent)
            data_root = self.root.parent.parent.parent
            if data_root != self.project:
                self.excluded.append(data_root)
        self.has_git = any((parent / ".git").exists() for parent in (self.project, *self.project.parents))
        self.lock = threading.RLock()
        self.folders = {}  # the project's folders as they are on the disk (place); asked anew each look
        # The app's own data is left out, where it lies inside the project.
        self.excluded = [path for path in self.excluded if path.is_relative_to(self.project)]
        self.counted = {}  # file -> (its size and time, its hash, what changed in it), so nothing is counted twice
        self.root.mkdir(parents=True, exist_ok=True)
        self.listed = {}   # file -> (its mode, the name of its content) in Git when the chat began
        self.contents = {}  # those contents that were asked for, as they stood in the folder
        self.sizes = {}    # how large the ones too large to ask for are
        if self.index_path.exists():
            self.index = json.loads(self.index_path.read_text(encoding="utf-8"))
            if self.index.get("git"):
                self.listed = self.read_list((self.root / "base.lst").read_bytes())
        else:
            self.index = {"files": {}, "limited": False, "bytes": 0}
            with open(self.root / "base.pack", "wb") as self.pack:
                if self.has_git and (found := self.git_state()):
                    listing, self.listed, dirty = found
                    self.index["git"] = True
                    (self.root / "base.lst").write_bytes(listing)
                    paths = sorted(dirty | self.unwatched())
                else:
                    paths, self.index["limited"] = self.paths()
                for path in paths:
                    self.capture(path)
            # In Git's list, and not in the folder when the chat began.
            self.index["gone"] = [name for name in paths if name in self.listed and name not in self.index["files"]]
            atomic_json(self.index_path, self.index)

    # Git ----------------------------------------------------------------------------------------------------------
    def ask(self, *args, **more) -> bytes | None:
        try:
            result = git(str(self.project), "--no-optional-locks", *args, **more)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout if result is not None and result.returncode == 0 else None

    def read_list(self, listing: bytes) -> dict:
        found = {}
        for row in listing.split(b"\0"):
            about, _, name = row.decode("utf-8", errors="replace").partition("\t")
            if name and about[:2] == "10" and SKIP.isdisjoint(name.split("/")):  # a file: no link, no other repository
                mode, content, _stage = about.split(" ")
                found[name] = (mode, content)
        return found

    def git_state(self):
        """(the list as Git gives it, {file: its content}, the files that are not as it says or that it has not). None: Git does not answer."""
        listing, prefix = self.ask("ls-files", "-s", "-z"), self.ask("rev-parse", "--show-prefix")
        status = self.ask("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all", "--no-renames", "--", ".")
        if listing is None or prefix is None or status is None or listing.count(b"\0") > MAX_LISTED:
            return None
        prefix, dirty = prefix.decode("utf-8", errors="replace").strip(), set()
        for row in status.decode("utf-8", errors="replace").split("\0"):
            if len(row) > 3 and row[1] != " " and row[3:].startswith(prefix):  # else only told to Git, and the file is as it was told
                name = row[3 + len(prefix):]
                if name and not name.endswith("/") and SKIP.isdisjoint(name.split("/")) and not self.left_out(name):
                    dirty.add(name)
        return listing, self.read_list(listing), dirty

    def unwatched(self) -> set:
        """Files Git was told not to look at, or that it keeps in another form than they have in the folder: their contents are not to be had
        from it. Of line ends alone it is only noted that they may be others."""
        told = (self.ask("ls-files", "-v", "-z") or b"").decode("utf-8", errors="replace").split("\0")
        found = {row[2:] for row in told if row[:1].islower()}
        left = [row[2:] for row in told if row[:1] == "S"]  # not laid out in the folder; or laid out, and told to be left alone
        if left and (self.ask("config", "--type=bool", "--get", "core.sparseCheckout") or b"").strip() != b"true":
            found.update(name for name in left if (self.project / name).is_file())
        about = self.ask("check-attr", "-z", "--stdin", "filter", "ident", "working-tree-encoding", "text", "eol", input="\0".join(self.listed).encode("utf-8")) if self.listed else b""
        rows = (about or b"").decode("utf-8", errors="replace").split("\0")
        said = [(name, what) for name, what, value in zip(rows[0::3], rows[1::3], rows[2::3]) if value not in ("unspecified", "unset")]
        found.update(name for name, what in said if what not in ("text", "eol"))
        self.index["ends"] = any(what in ("text", "eol") for _name, what in said) or (self.ask("config", "--get", "core.autocrlf") or b"").strip().lower() in (b"true", b"input")
        return found & set(self.listed)

    def fetch(self, names) -> None:
        """The contents of these files when the chat began, from Git, all at one asking."""
        names = [name for name in names if name in self.listed and name not in self.contents]
        if not names:
            return
        asked = "".join(self.listed[name][1] + "\n" for name in names).encode()
        sizes = [row.rpartition(b" ")[2] for row in (self.ask("cat-file", "--batch-check", input=asked) or b"").splitlines()]
        self.sizes.update((name, int(size)) for name, size in zip(names, sizes) if size.isdigit() and int(size) > MAX_BYTES)
        self.contents.update((name, None) for name in names if name in self.sizes)
        names = [name for name in names if name not in self.contents]
        told = self.ask("cat-file", "--batch", input="".join(self.listed[name][1] + "\n" for name in names).encode()) if names else b""
        at, told = 0, told or b""
        for name in names:
            head, _, _rest = told[at:at + 300].partition(b"\n")
            parts = head.split(b" ")
            if len(parts) != 3 or parts[1] != b"blob":
                self.contents[name] = None  # Git has it no more
                at += len(head) + 1 if parts[-1:] == [b"missing"] else 0
                continue
            begin = at + len(head) + 1
            self.contents[name], at = told[begin:begin + int(parts[2])], begin + int(parts[2]) + 1

    def before(self, relative: str, old: dict, new: bytes) -> bytes | None:
        """What the file was when the chat began; None: it was not kept."""
        if "at" in old:
            with open(self.root / "base.pack", "rb") as pack:
                pack.seek(old["at"])
                return pack.read(old["bytes"])
        if old.get("blob"):  # a chat of an earlier version: a copy in a file of its own
            return (self.root / old["blob"]).read_bytes()
        if "content" in old:
            self.fetch([relative])
            content = self.contents.get(relative)
            return one_way(content, new) if content is not None and self.index.get("ends") else content
        return None

    def size_before(self, relative: str, old: dict | None) -> int:
        """How large the file was when the chat began; 0: it was not there, or nobody knows."""
        if not old:
            return 0
        if old.get("bytes") is not None:
            return old["bytes"]
        self.fetch([relative])
        return self.sizes.get(relative) or len(self.contents.get(relative) or b"")

    def was(self, relative: str) -> dict | None:
        if relative in self.index["files"]:
            return self.index["files"][relative]
        if relative in self.listed and relative not in self.index["gone"]:
            return {"content": self.listed[relative][1], "bytes": None, "hash": None, "binary": False}
        return None

    def looked_at(self) -> tuple[list, bool]:
        """The files that may be other than when the chat began."""
        if not self.index.get("git"):
            paths, limited = self.paths()
            return sorted(set(paths) | set(self.index["files"])), limited
        found = self.git_state()
        if found is None:
            return sorted(self.index["files"]), True
        _listing, now, dirty = found
        moved = {name for name in now.keys() | self.listed.keys() if now.get(name) != self.listed.get(name)}
        rows = sorted(dirty | moved | set(self.index["files"]))
        self.fetch([name for name in rows if name not in self.index["files"]])
        return rows, False

    def paths(self):
        try:
            result = git(str(self.project), "ls-files", "-z", "--cached", "--others", "--exclude-standard") if self.has_git else None
            if result is not None and result.returncode == 0:
                names = list(dict.fromkeys(result.stdout.decode("utf-8", errors="replace").split("\0")))
                names = [name for name in names if name and SKIP.isdisjoint(name.split("/")) and not self.left_out(name)]
                return names[:MAX_FILES], len(names) > MAX_FILES
        except (OSError, __import__("subprocess").TimeoutExpired):
            pass
        names = []
        for directory, folders, files in os.walk(self.project, followlinks=False):
            if any(Path(directory).resolve().is_relative_to(excluded) for excluded in self.excluded):
                folders[:] = []
                continue
            folders[:] = [name for name in folders if name not in SKIP and not name.startswith(".test") and not (Path(directory) / name).is_symlink()]
            for name in files:
                names.append((Path(directory) / name).relative_to(self.project).as_posix())
                if len(names) >= MAX_FILES:
                    return names, True
        return names, False

    def place(self, relative: str) -> Path:
        """Where a file of the project really is. Its folder is resolved once for all its files:
        asking the system about each of thousands of files took most of every look at the changes."""
        folder, _, name = relative.rpartition("/")
        if folder not in self.folders:
            self.folders[folder] = (self.project / folder).resolve()
        path = self.folders[folder] / name
        return path.resolve() if path.is_symlink() else path

    def left_out(self, relative: str) -> bool:
        return bool(self.excluded) and any(self.place(relative).is_relative_to(excluded) for excluded in self.excluded)

    def capture(self, relative: str):
        path = self.place(relative)
        if not path.is_relative_to(self.project) or path.is_symlink() or not path.is_file():
            return
        try:
            size = path.stat().st_size
            record = {"bytes": size, "hash": None, "binary": True, "mtime_ns": path.stat().st_mtime_ns}
            if size <= MAX_BYTES and self.index["bytes"] + size <= MAX_TOTAL:
                raw = path.read_bytes()
                record["hash"] = digest(raw)
                record["binary"] = b"\0" in raw[:8192]
                record.update(at=self.pack.tell(), bytes=len(raw))
                self.pack.write(raw)
                self.index["bytes"] += len(raw)
            else:
                self.index["limited"] = True
                record["mtime_ns"] = path.stat().st_mtime_ns
            self.index["files"][relative] = record
        except OSError:
            self.index["limited"] = True

    def before_tool(self, payload):
        # Files created after the session starts are deliberately absent from the baseline.
        # Capturing them here would incorrectly erase their "new file" status.
        return None

    def summary(self, force_hash=False):
        with self.lock:
            self.folders.clear()
            paths, limited = self.looked_at()
            files = []
            for relative in paths:
                path = self.place(relative)
                if not path.is_relative_to(self.project):
                    continue
                old = self.was(relative)
                try:
                    found = path.stat()
                    exists = stat.S_ISREG(found.st_mode)
                except OSError:
                    found, exists = None, False
                if not old and not exists:
                    continue
                try:
                    size = found.st_size if exists else 0
                    if not force_hash and old and exists and size == old["bytes"] and found.st_mtime_ns == old.get("mtime_ns"):
                        continue
                    seen = (size, found.st_mtime_ns) if exists else None
                    known = self.counted.get(relative)
                    if known and seen and known[0] == seen and not force_hash:
                        if known[2]:
                            files.append(known[2])
                        continue
                    kept = old and ("at" in old or old.get("blob") or "content" in old)
                    if size > MAX_BYTES or old and not kept:
                        unchanged = old and exists and size == old["bytes"] and found.st_mtime_ns == old.get("mtime_ns")
                        if not unchanged:
                            files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A",
                                          "binary": True, "old_bytes": self.size_before(relative, old), "new_bytes": size,
                                          "limited": True, "added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0})
                        continue
                    raw = path.read_bytes() if exists else b""
                    mark = digest(raw) if exists else None
                    if old and exists and mark == old.get("hash"):
                        self.counted[relative] = (seen, mark, None)
                        continue
                    if known and exists and known[1] == mark:
                        self.counted[relative] = (seen, mark, known[2])
                        if known[2]:
                            files.append(known[2])
                        continue
                    previous = self.before(relative, old, raw) if old else b""
                    if previous is None:  # too large to be fetched, or Git has thrown it away since
                        files.append({"path": relative, "status": "M" if exists else "D", "binary": True, "old_bytes": self.size_before(relative, old), "new_bytes": len(raw), "limited": True, "added": 0, "removed": 0,
                                      "chars_added": 0, "chars_removed": 0})
                        continue
                    if old and exists and previous == raw:
                        self.counted[relative] = (seen, mark, None)
                        continue
                    binary = is_binary(raw) or is_binary(previous)
                    metrics = {"added": 0, "removed": 0, "chars_added": 0, "chars_removed": 0}
                    if not binary:
                        metrics = counts(decode(previous), decode(raw))
                    files.append({"path": relative, "status": "M" if old and exists else "D" if old else "A", "mark": (mark or "")[:12],
                                  "binary": bool(binary), "old_bytes": len(previous), "new_bytes": len(raw), **metrics})
                    if seen:
                        self.counted[relative] = (seen, mark, files[-1])
                except OSError:
                    limited = True
            totals = {key: sum(file.get(key, 0) for file in files) for key in ("added", "removed", "chars_added", "chars_removed", "old_bytes", "new_bytes")}
            return {"files": files, "count": len(files), "limited": limited or self.index["limited"], "scope": "session", **totals}

    def diff(self, relative):
        with self.lock:
            path = (self.project / relative).resolve()
            if not path.is_relative_to(self.project):
                raise ValueError("Path outside project")
            old = self.was(relative)
            sizes = {"old_bytes": self.size_before(relative, old), "new_bytes": path.stat().st_size if path.is_file() else 0}
            if max(sizes.values()) > MAX_BYTES:  # no copy is kept of such a file: what it was before is not to be had
                return {"path": relative, "content": "", "large": True, **({"lost": True} if old and self.before(relative, old, b"") is None else {}), **sizes}
            raw = path.read_bytes() if path.is_file() else b""
            kept = self.before(relative, old, raw) if old else b""
            previous = kept or b""
            if is_binary(previous) or is_binary(raw) or kept is None:
                return {"path": relative, "content": "", "binary": True, **({"lost": True} if kept is None else {}), **sizes}
            before, after = decode(previous), decode(raw)
            content = "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                                  fromfile="a/" + relative if old else "/dev/null",
                                                  tofile="b/" + relative if path.is_file() else "/dev/null", n=4))
            return {"path": relative, "content": content, "scope": "session", **counts(before, after)}

    def sides(self, relative) -> tuple:
        """(the bytes a file had when the chat began, its path now), for what is shown and not compared. None: there was no
        file then or no copy of it was kept; there is none now."""
        with self.lock:
            path, old = (self.project / relative).resolve(), self.was(relative)
            if not path.is_relative_to(self.project):
                raise ValueError("Path outside project")
            return self.before(relative, old, b"") if old else None, path if path.is_file() else None
